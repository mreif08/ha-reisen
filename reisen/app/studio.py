"""Filmstudio: erzeugt Videos zu Reisen, Monaten und Jahren ohne geöffnete Seite.

Ein unsichtbarer Browser in der App malt den Film Bild für Bild (render.html), ffmpeg macht daraus ein H.264-Video.
"""
import asyncio
import hashlib
import json
import logging
import os
import secrets
import shutil
import signal
import time
from pathlib import Path

LOG = logging.getLogger("reisen.film")
FPS = 25
STAND = 1            # erhöhen, wenn alle Filme neu entstehen sollen
QUIET = 30 * 60      # nach neuen Fotos erst Ruhe abwarten
TIMEOUT = 45 * 60


def ffmpeg():
    if p := shutil.which("ffmpeg"):
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def chrome():
    return os.environ.get("CHROME") or shutil.which("chromium") or shutil.which("google-chrome")


class Studio:
    def __init__(self, db, engine, folder, options, port=8099):
        self.db, self.e, self.dir, self.o, self.port = db, engine, Path(folder), options, port
        self.queue, self.job, self.seen, self.wake = [], None, {}, asyncio.Event()

    # ---------- Was ist fällig? ----------
    def signature(self, p):
        """Ändert sich, wenn Fotos, Titel oder bestätigte erste Male des Zeitraums sich ändern."""
        a, b = p["a"] - 1800, p["b"] + 1800
        parts = [STAND, self.format(), self.music() and self.music().stat().st_size,
                 self.db.all("SELECT id, star, owner FROM photos WHERE ts>=? AND ts<? ORDER BY id", a, b),
                 self.db.all("SELECT key, title FROM firsts WHERE status='ja' AND ts>=? AND ts<? ORDER BY key", a, b),
                 self.db.all("SELECT title FROM trips WHERE title IS NOT NULL AND start>=? AND start<? ORDER BY start", a, b)]
        return hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:16]

    def due(self, now=None):
        """Zeiträume, deren Film fehlt oder veraltet ist; die neuesten zuerst."""
        now = now or time.time()
        have = {r["key"]: r for r in self.db.all("SELECT * FROM films WHERE key IS NOT NULL")}
        out = []
        for p in self.e.periods(now):
            if not p["done"] or p["kind"] == "vorschau" and not self.e.db.one("SELECT 1 x FROM moves LIMIT 1"):
                continue
            r, sig = self.find(have, p["key"]), self.signature(p)
            if r and (r["hidden"] or r["sig"] == sig):
                self.seen.pop(p["key"], None)
                continue
            if r:                                  # vorhanden, aber überholt: Änderungen erst sammeln
                last = self.seen.get(p["key"])
                if not last or last[0] != sig:
                    self.seen[p["key"]] = (sig, now)
                    continue
                if now - last[1] < QUIET:
                    continue
            out.append(p["key"])
        return out

    @staticmethod
    def find(have, key):
        if key in have or not key.startswith("reise:"):
            return have.get(key)
        t = int(key[6:])     # der Beginn einer Reise kann sich um Minuten verschieben
        return next((r for k, r in have.items() if k.startswith("reise:") and abs(int(k[6:]) - t) < 3600), None)

    def order(self, key):
        if key not in self.queue and not (self.job and self.job["key"] == key):
            self.queue.append(key)
        self.wake.set()

    def format(self):
        return "quer" if self.o.get("film_format") == "quer" else "hoch"

    def music(self):
        return next(iter(sorted(self.dir.glob("musik.*"))), None)

    def status(self):
        j = self.job
        return {"job": j and {"key": j["key"], "label": j["label"], "pct": round(100 * j["done"] / j["total"]) if j["total"] else 0},
                "waiting": len(self.queue), "music": bool(self.music()), "auto": self.o.get("filme_automatisch", True), "can": bool(chrome())}

    # ---------- Herstellen ----------
    async def loop(self):
        await asyncio.sleep(90 if not os.environ.get("DEV") else 5)
        fails = {}
        while True:
            try:
                self.wake.clear()
                manual = bool(self.queue)
                key = self.queue.pop(0) if manual else None
                if not key and self.o.get("filme_automatisch", True) and self.e.home and not self.e.error and self.settled():
                    key = next((k for k in self.due() if fails.get(k, (0, 0))[1] < time.time()), None)
                if key and chrome():
                    try:
                        await self.make(key)
                        fails.pop(key, None)
                    except Exception as e:
                        n = fails.get(key, (0, 0))[0] + 1
                        fails[key] = (n, time.time() + min(86400, 1800 * 4 ** n))
                        LOG.warning("Film konnte nicht erstellt werden (Versuch %d): %s", n, e or type(e).__name__)
                    self.e.rev += 1
                    continue
            except Exception:
                LOG.exception("Fehler im Filmstudio")
            try:
                await asyncio.wait_for(self.wake.wait(), 600 if not os.environ.get("DEV") else 5)
            except asyncio.TimeoutError:
                pass

    def settled(self):
        """Erst wenn Ortsnamen da sind, sonst stünde 'Unterwegs' im Film."""
        return not self.db.one("SELECT 1 x FROM places WHERE done=0 AND tries<4")

    async def make(self, key):
        p = self.e.period(key)
        if not p:
            raise ValueError("Zeitraum nicht gefunden")
        sig, began = self.signature(p), time.time()
        name = secrets.token_hex(8)
        job = self.job = {"key": key, "label": p["label"], "token": secrets.token_hex(16), "done": 0, "total": 0, "format": self.format(), "long": p["kind"] != "vorschau",
                          "end": asyncio.get_running_loop().create_future(), "enc": None, "tmp": self.dir / f"{name}.rohfilm.mp4", "maps": None}
        profile = f"/tmp/film-{name}"
        env = {k: v for k, v in os.environ.items() if k != "SUPERVISOR_TOKEN"}
        browser = None
        try:
            size = "1920,1080" if job["format"] == "quer" else "1080,1920"
            browser = await asyncio.create_subprocess_exec(
                "nice", "-n", "15", chrome(), "--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                "--ignore-gpu-blocklist", "--mute-audio", "--no-first-run", "--disable-extensions", "--disable-background-networking", "--disable-component-update", "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding", f"--window-size={size}", f"--user-data-dir={profile}", f"http://127.0.0.1:{self.port}/static/render.html#{job['token']}",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, start_new_session=True, env=env)
            gone = asyncio.create_task(browser.wait())
            await asyncio.wait({gone, job["end"]}, timeout=TIMEOUT, return_when=asyncio.FIRST_COMPLETED)
            gone.cancel()
            if not job["end"].done():
                raise RuntimeError("Browser beendet" if browser.returncode is not None else "Zeit überschritten")
            job["end"].result()
            enc = job["enc"]
            enc.stdin.close()
            if await asyncio.wait_for(enc.wait(), 600):
                raise RuntimeError("Videoformat ließ sich nicht schreiben")
            await self.store(p, sig, name, job, began)
        finally:
            for proc in (browser, job["enc"]):
                if proc and proc.returncode is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    await proc.wait()
            job["tmp"].unlink(missing_ok=True)
            shutil.rmtree(profile, ignore_errors=True)
            self.job = None

    async def store(self, p, sig, name, job, began):
        file, poster = f"{name}.mp4", f"{name}.jpg"
        job["tmp"].rename(self.dir / file)
        x = await asyncio.create_subprocess_exec(ffmpeg(), "-v", "error", "-y", "-ss", "2.4", "-i", str(self.dir / file), "-frames:v", "1", "-vf", "scale=420:-2", str(self.dir / poster))
        await x.wait()
        old = self.find({r["key"]: r for r in self.db.all("SELECT * FROM films WHERE key IS NOT NULL")}, p["key"])
        if old:
            self.remove(old, forget=True)
        size = (self.dir / file).stat().st_size
        self.db.run("INSERT INTO films(file,name,year,size,created,key,sig,label,poster,start,secs) VALUES(?,?,?,?,?,?,?,?,?,?,?)", file, f"{p['file']}.mp4",
                    self.e.day(p["b"] - 1).year, size, time.time(), p["key"], sig, p["label"], poster, p["a"], job["total"] / FPS)
        LOG.info("Film fertig: %s, %d s Laufzeit, %.0f MB, in %d s erstellt, Kartenhintergrund: %s", p["kind"], job["total"] / FPS, size / 1e6, time.time() - began, "ja" if job["maps"] else "nein")

    def remove(self, r, forget=False):
        """Automatische Filme bleiben als gelöscht vermerkt, damit sie nicht von selbst wiederkommen."""
        for f in (r["file"], r["poster"]):
            if f:
                (self.dir / f).unlink(missing_ok=True)
        if r["key"] and not forget:
            self.db.run("UPDATE films SET hidden=1, file='', poster=NULL WHERE id=?", r["id"])
        else:
            self.db.run("DELETE FROM films WHERE id=?", r["id"])

    # ---------- Gegenstelle der Seite render.html ----------
    async def begin(self, frames, maps):
        j = self.job
        j["total"], j["maps"], secs = frames, maps, frames / FPS
        song = self.music()
        sound = ["-stream_loop", "-1", "-i", str(song)] if song else []
        mix = ["-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "160k", "-af", f"afade=t=in:d=0.8,afade=t=out:st={max(0, secs - 2.5):.2f}:d=2.5"] if song else []
        j["enc"] = await asyncio.create_subprocess_exec(
            "nice", "-n", "15", ffmpeg(), "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-", *sound, *mix, "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-threads", "2", "-t", f"{secs:.2f}", "-movflags", "+faststart", str(j["tmp"]),
            stdin=asyncio.subprocess.PIPE, start_new_session=True)

    async def frame(self, body):
        self.job["enc"].stdin.write(body)
        await self.job["enc"].stdin.drain()
        self.job["done"] += 1

    def finish(self, error=None):
        end = self.job["end"]
        if not end.done():
            end.set_exception(RuntimeError(error[:300])) if error else end.set_result(True)
