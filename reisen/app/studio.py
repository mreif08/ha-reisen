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
import subprocess
import time
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

LOG = logging.getLogger("reisen.film")
FPS = 25
STAND = 1            # erhöhen, wenn alle Filme neu entstehen sollen
QUIET = 30 * 60      # nach neuen Fotos erst Ruhe abwarten
LATER = 3 * 86400
FOLDERS = {"hoch": "reisen-hochkant", "quer": "reisen-quer"}      # je eine Jellyfin-Bibliothek
ASK_DAYS = 60        # ältere Zeiträume nicht mehr von selbst ansprechen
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
        self.queue, self.job, self.seen, self.open, self.wake = [], None, {}, [], asyncio.Event()

    # ---------- Was ist fällig? ----------
    def signature(self, p):
        """Ändert sich, wenn Fotos, Titel oder bestätigte erste Male des Zeitraums sich ändern."""
        a, b = p["a"] - 1800, p["b"] + 1800
        parts = [STAND, "hoch", self.music() and self.music().stat().st_size,
                 self.db.all("SELECT id, star, owner FROM photos WHERE ts>=? AND ts<? ORDER BY id", a, b),
                 self.db.all("SELECT key, title FROM firsts WHERE status='ja' AND ts>=? AND ts<? ORDER BY key", a, b),
                 self.db.all("SELECT title FROM trips WHERE title IS NOT NULL AND start>=? AND start<? ORDER BY start", a, b)]
        said = self.db.all("SELECT id, caption FROM photos WHERE caption IS NOT NULL AND ts>=? AND ts<? ORDER BY id", a, b)
        here = {x for r in self.db.all("SELECT DISTINCT p.id, p.town FROM stays s JOIN places p ON p.id=s.place WHERE s.end>=? AND s.start<?", a, b) for x in (f"place:{r['id']}", f"town:{r['town']}")}
        lo, hi = self.e.day(p["a"]).isoformat(), self.e.day(p["b"] - 1).isoformat()
        notes = [n for n in self.db.all("SELECT * FROM notes WHERE kind != 'nix' ORDER BY id")
                 if (n["place"] in here or not n["place"]) and not (n["von"] and n["von"] > hi) and not (n["bis"] and n["bis"] < lo)]
        if said or notes:
            parts.append([said, notes])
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
        if self.o.get("film_abfrage", True):       # nur, was ausdrücklich gewünscht ist
            yes = {r["key"]: r for r in self.db.all("SELECT * FROM filmwunsch WHERE answer='ja'")}
            self.open = [k for k in out if not self.find(yes, k)]
            out = [k for k in out if self.find(yes, k)]
        else:
            self.open = []
        return out

    # ---------- Rückfrage ----------
    def questions(self, now=None):
        """Offene Fragen 'Soll daraus ein Film werden?'; die neuesten zuerst."""
        now = now or time.time()
        if not self.o.get("filme_automatisch", True):
            return []
        self.due(now)
        said = {r["key"]: r for r in self.db.all("SELECT * FROM filmwunsch")}
        out = []
        for key in self.open:
            r, p = self.find(said, key), self.e.period(key)
            if r and r["until"] and r["until"] > now or self.job and self.job["key"] == key or key in self.queue or not p or now - p["b"] > ASK_DAYS * 86400:
                continue
            out.append(key)
        return out

    def answer(self, key, what):
        old = self.find({r["key"]: r for r in self.db.all("SELECT * FROM filmwunsch")}, key)
        if old:
            self.db.run("DELETE FROM filmwunsch WHERE key=?", old["key"])
        until = {"spaeter": time.time() + LATER, "nein": 9e12}.get(what)
        self.db.run("INSERT OR REPLACE INTO filmwunsch VALUES(?,?,?,?)", key, what, until, None if what == "spaeter" else time.time())
        if what == "ja":
            self.order(key)

    def check(self, key):
        """Was für einen guten Film noch fehlt."""
        p = self.e.period(key)
        if not p:
            return None
        b = self.e.build(self.e.day(p["b"] - 1).year, "alle", p)
        shots = [f for f in b["photos"]]
        per = {}
        for f in shots:
            d = self.e.day(f["ts"]).isoformat()
            per[d] = per.get(d, 0) + 1
        days = {d["day"] for t in b["trips"] for d in t["days"]}
        sights = [x for x in b["places"] if x["kind"] == "sehenswert" and not x["hidden"]]
        days |= {self.e.day(v["start"]).isoformat() for x in sights for v in x["visits"]}
        lo, hi = self.e.day(p["a"]).isoformat(), self.e.day(p["b"] - 1).isoformat()
        have = self.find({r["key"]: r for r in self.db.all("SELECT * FROM films WHERE key IS NOT NULL AND hidden=0")}, key)
        own = {f["owner"] for f in shots}
        return {"key": p["key"], "kind": p["kind"], "label": p["label"], "a": p["a"], "b": min(p["b"], time.time()), "photos": len(shots), "exists": bool(have),
                "days": [{"day": d, "n": per.get(d, 0)} for d in sorted(days | set(per)) if lo <= d <= hi], "sights": [x["name"] for x in sights if x["id"] not in own][:6],
                "firsts": sum(not f["sure"] and p["a"] - 43200 <= f["ts"] < p["b"] + 43200 for f in b["firsts"]), "kids": sum(None in t["kids"].values() for t in b["trips"])}

    async def push(self):
        """Einmal je Frage aufs Handy, nur tagsüber."""
        to = self.o.get("benachrichtigen") or []
        hour = datetime.fromtimestamp(time.time(), self.e.tz).hour
        if not to or not 10 <= hour < 20 or self.e.preview:
            return
        said = {r["key"]: r for r in self.db.all("SELECT * FROM filmwunsch")}
        for key in self.questions()[:1]:
            r = self.find(said, key)
            if r and r["pushed"] and not (r["until"] and r["until"] < time.time() and r["pushed"] < r["until"]):
                continue
            c = self.check(key)
            empty = sum(not d["n"] for d in c["days"])
            text = "Noch keine Fotos dabei. Wollt ihr welche ergänzen?" if not c["photos"] else f"{c['photos']} Foto{'s' if c['photos'] != 1 else ''} dabei" + (f", an {empty} Tag{'en' if empty != 1 else ''} fehlen noch welche." if empty else ".")
            slug = os.environ.get("HOSTNAME", "").replace("-", "_")
            data = {"title": f"Film „{c['label']}“ erstellen?", "message": text, "data": {"tag": "reisen-film", "clickAction": f"/{slug}", "url": f"/{slug}", "channel": "Reisen"}}
            ok = False
            for name in to:
                try:
                    await self.e.act("notify", name.removeprefix("notify."), data)
                    ok = True
                except Exception as e:
                    LOG.warning("Nachricht an %s ging nicht raus: %s", name, e or type(e).__name__)
            if ok:
                self.db.run("INSERT INTO filmwunsch VALUES(?,NULL,NULL,?) ON CONFLICT(key) DO UPDATE SET pushed=excluded.pushed, until=NULL, answer=NULL", r["key"] if r else key, time.time())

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

    def missing(self):
        """Fertige Filme, denen bei 'beide' noch das Querformat fehlt."""
        if self.o.get("film_format") != "beide":
            return []
        return [r["key"] for r in self.db.all("SELECT key FROM films WHERE key IS NOT NULL AND hidden=0 AND alt IS NULL AND coalesce(fmt,'hoch')='hoch' ORDER BY start DESC") if self.e.period(r["key"])]

    def music(self):
        return next(iter(sorted(self.dir.glob("musik.*"))), None)

    def status(self):
        j = self.job
        return {"job": j and {"key": j["key"], "label": j["label"], "pct": round(100 * j["done"] / j["total"]) if j["total"] else 0},
                "waiting": len(self.queue), "music": bool(self.music()), "jellyfin": self.jellyfin(), "auto": self.o.get("filme_automatisch", True), "can": bool(chrome()), "ask": self.o.get("film_abfrage", True)}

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
                if not key and self.o.get("film_abfrage", True) and self.e.home and not self.e.error and self.settled():
                    await self.push()
                alt = None
                if not key and self.e.home and not self.e.error and self.settled():
                    alt = next((k for k in self.missing() if fails.get(k, (0, 0))[1] < time.time()), None)
                if (key or alt) and chrome():
                    key, second = key or alt, not key
                    try:
                        await self.make(key, second)
                        fails.pop(key, None)
                    except Exception as e:
                        n = fails.get(key, (0, 0))[0] + 1
                        fails[key] = (n, time.time() + min(86400, 1800 * 4 ** n))
                        LOG.warning("Film konnte nicht erstellt werden (Versuch %d): %s", n, e or type(e).__name__)
                    self.e.rev += 1
                    continue
                if await asyncio.to_thread(self.export):
                    self.e.rev += 1
            except Exception:
                LOG.exception("Fehler im Filmstudio")
            try:
                await asyncio.wait_for(self.wake.wait(), 600 if not os.environ.get("DEV") else 5)
            except asyncio.TimeoutError:
                pass

    def settled(self):
        """Erst wenn Ortsnamen da sind, sonst stünde 'Unterwegs' im Film."""
        return not self.db.one("SELECT 1 x FROM places WHERE done=0 AND tries<4")

    async def make(self, key, second=False):
        p = self.e.period(key)
        if not p:
            raise ValueError("Zeitraum nicht gefunden")
        sig, began = self.signature(p), time.time()
        name = secrets.token_hex(8)
        job = self.job = {"key": key, "label": p["label"] + (" im Querformat" if second else ""), "token": secrets.token_hex(16), "done": 0, "total": 0, "format": "quer" if second else self.format(), "long": p["kind"] != "vorschau",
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
            await (self.store_alt if second else self.store)(p, sig, name, job, began)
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

    async def store_alt(self, p, sig, name, job, began):
        r = self.find({r["key"]: r for r in self.db.all("SELECT * FROM films WHERE key IS NOT NULL AND hidden=0")}, p["key"])
        if not r:
            raise RuntimeError("Hochkantfilm fehlt")
        file = self.dir / f"{name}.mp4"
        job["tmp"].rename(file)
        self.db.run("UPDATE films SET alt=?, alt_size=? WHERE id=?", file.name, file.stat().st_size, r["id"])
        LOG.info("Film fertig: %s im Querformat, %d s Laufzeit, %.0f MB, in %d s erstellt", p["kind"], job["total"] / FPS, file.stat().st_size / 1e6, time.time() - began)

    # ---------- Übergabe an Jellyfin ----------
    def target(self):
        """Eingebundene Freigabe oder None. Nie in einen gewöhnlichen Ordner schreiben, der läge auf der HA-Platte."""
        want = (self.o.get("jellyfin_ordner") or "").strip().rstrip("/")
        if not want:
            return None
        p = Path(want if want.startswith("/") else f"/media/{want}")
        mount = next((q for q in [p, *p.parents] if os.path.ismount(q) and str(q) not in ("/", "/media")), None)
        return p if mount or os.environ.get("DEV") and p.is_dir() else None

    def jellyfin(self):
        if not self.o.get("jellyfin_ordner"):
            return None
        return {"ok": bool(self.target()) and not getattr(self, "export_error", None), "error": getattr(self, "export_error", None),
                "waiting": self.db.one("SELECT count(*) n FROM films WHERE key IS NOT NULL AND hidden=0 AND (exported IS NULL OR exported != file || '|' || coalesce(alt,''))")["n"]}

    def forget_exported(self, r):
        if r.get("outname"):
            self.db.put("export_weg", sorted({*self.db.get("export_weg", []), r["outname"]}))

    def export(self):
        """Neue Filme kopieren, ersetzte und gelöschte entfernen. Läuft im Hintergrundfaden."""
        base = self.target()
        if not base:
            return False
        did = False
        try:
            rows = self.db.all("SELECT * FROM films WHERE key IS NOT NULL AND hidden=0 ORDER BY id")
            live = {r["outname"] for r in rows if r["outname"]}
            for name in self.db.get("export_weg", []):
                if name not in live:
                    for folder in FOLDERS.values():
                        for end in (".mp4", ".nfo", "-poster.jpg"):
                            (base / folder / (name + end)).unlink(missing_ok=True)
                self.db.put("export_weg", [n for n in self.db.get("export_weg", []) if n != name])
            for r in rows:
                state = f"{r['file']}|{r['alt'] or ''}"
                if r["exported"] == state:
                    continue
                name = r["outname"] or " ".join("".join(c if c.isalnum() or c in " .-_" else " " for c in r["name"].removesuffix(".mp4")).split())
                clash = {x["outname"] for x in self.db.all("SELECT outname FROM films WHERE id != ? AND outname IS NOT NULL", r["id"])}
                while name in clash:
                    name += " 2"
                for fmt, file in ((r["fmt"] or "hoch", r["file"]), ("quer", r["alt"])):
                    if file and (self.dir / file).is_file():
                        self.copy(base / FOLDERS[fmt], name, self.dir / file, r)
                self.db.run("UPDATE films SET exported=?, outname=? WHERE id=?", state, name, r["id"])
                LOG.info("Film an Jellyfin übergeben: %s", r["key"].split(":")[0])
                did = True
            if getattr(self, "export_error", None):
                did = True
            self.export_error = None
        except OSError as e:
            if getattr(self, "export_error", None) != (e.strerror or str(e)):
                LOG.warning("Übergabe an Jellyfin fehlgeschlagen: %s", e.strerror or e)
                did = True
            self.export_error = e.strerror or str(e)
        return did

    def copy(self, folder, name, src, r):
        folder.mkdir(exist_ok=True)
        poster = self.dir / f"{src.stem}.gross.jpg"
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", "2.4", "-i", str(src), "-frames:v", "1", "-q:v", "3", str(poster)], timeout=120)
        kind, day = r["key"].split(":")[0], self.e.day(r["start"])
        title = {"reise": f"Reise {r['label']}", "jahr": f"Reisejahr {r['label']}"}.get(kind, r["label"])
        nfo = (f'<?xml version="1.0" encoding="UTF-8"?>\n<movie>\n  <title>{escape(title)}</title>\n  <sorttitle>{day.isoformat()} {escape(title)}</sorttitle>\n'
               f"  <plot>{escape(self.plot(r, kind))}</plot>\n  <premiered>{day.isoformat()}</premiered>\n  <year>{day.year}</year>\n  <genre>Reisen</genre>\n  <lockdata>true</lockdata>\n</movie>\n")
        part = folder / f".{name}.teil"      # Jellyfin übergeht versteckte Dateien, der Film erscheint erst fertig
        try:
            shutil.copyfile(src, part)
            if part.stat().st_size != src.stat().st_size:
                raise OSError("Kopie unvollständig")
            (folder / f"{name}.nfo").write_text(nfo, encoding="utf-8")
            if poster.is_file():
                shutil.copyfile(poster, folder / f"{name}-poster.jpg")
            os.replace(part, folder / f"{name}.mp4")
        finally:
            part.unlink(missing_ok=True)
            poster.unlink(missing_ok=True)

    def plot(self, r, kind):
        p = self.e.period(r["key"]) if kind == "reise" else None
        why = next((t["why"] for t in self.e.build(self.e.day(p["b"]).year, "alle", p)["trips"] if t.get("why")), None) if p else None
        if why:
            return f"{why}. " + self.plot({**r, "key": "x"}, kind)
        d = self.e.day(r["start"])
        return {"reise": f"Reisefilm, Beginn am {d.day}.{d.month}.{d.year}.", "monat": f"Alle Wege und Ausflüge im {r['label']}.", "jahr": f"Unser Reisejahr {r['label']}."}.get(kind, "Vorschaufilm der App Reisen.")

    async def store(self, p, sig, name, job, began):
        file, poster = f"{name}.mp4", f"{name}.jpg"
        job["tmp"].rename(self.dir / file)
        x = await asyncio.create_subprocess_exec(ffmpeg(), "-v", "error", "-y", "-ss", "2.4", "-i", str(self.dir / file), "-frames:v", "1", "-vf", "scale=420:-2", str(self.dir / poster))
        await x.wait()
        old = self.find({r["key"]: r for r in self.db.all("SELECT * FROM films WHERE key IS NOT NULL")}, p["key"])
        if old:
            self.remove(old, forget=True)
        size = (self.dir / file).stat().st_size
        said = self.find({r["key"]: r for r in self.db.all("SELECT * FROM filmwunsch")}, p["key"])
        if said:                      # Wunsch erfüllt; neue Fotos lösen eine neue Frage aus
            self.db.run("DELETE FROM filmwunsch WHERE key=?", said["key"])
        self.db.run("INSERT INTO films(file,name,year,size,created,key,sig,label,poster,start,secs,fmt) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", file, f"{p['file']}.mp4",
                    self.e.day(p["b"] - 1).year, size, time.time(), p["key"], sig, p["label"], poster, p["a"], job["total"] / FPS, job["format"])
        LOG.info("Film fertig: %s, %d s Laufzeit, %.0f MB, in %d s erstellt, Kartenhintergrund: %s", p["kind"], job["total"] / FPS, size / 1e6, time.time() - began, "ja" if job["maps"] else "nein")

    def remove(self, r, forget=False):
        """Automatische Filme bleiben als gelöscht vermerkt, damit sie nicht von selbst wiederkommen."""
        self.forget_exported(r)
        for f in (r["file"], r["poster"], r["alt"]):
            if f:
                (self.dir / f).unlink(missing_ok=True)
        if r["key"] and not forget:
            self.db.run("UPDATE films SET hidden=1, file='', poster=NULL, alt=NULL, exported=NULL, outname=NULL WHERE id=?", r["id"])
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
