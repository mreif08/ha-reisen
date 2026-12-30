"""Holt Standorte aus Home Assistant, rechnet daraus Aufenthalte, Fahrten, Reisen und Kennzahlen."""
import asyncio
import json
import logging
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import geo

LOG = logging.getLogger("reisen")
PREVIEW_DAYS = 10
PLACE_MIN = 20 * 60


class Engine:
    def __init__(self, store, lookup, session, options, api, token):
        self.db, self.look, self.s, self.o, self.api = store, lookup, session, options, api
        self.head = {"Authorization": f"Bearer {token}"}
        self.tz = ZoneInfo("Europe/Berlin")
        self.home, self.zones, self.people, self.dark = None, [], [], False
        self.error, self.rev = None, 0
        self.first = date.fromisoformat(options.get("start") or "2027-01-01")

    # ---------- Zeit ----------
    @property
    def start(self):
        return datetime(self.first.year, self.first.month, self.first.day, tzinfo=self.tz).timestamp()

    @property
    def preview(self):
        return time.time() < self.start and not self.db.get("live")

    def day(self, ts):
        return datetime.fromtimestamp(ts, self.tz).date()

    def nights(self, a, b):
        """Zählt, wie oft 3 Uhr nachts in den Zeitraum fällt."""
        d, n = self.day(a), 0
        while d <= self.day(b):
            n += a < datetime(d.year, d.month, d.day, 3, tzinfo=self.tz).timestamp() < b
            d += timedelta(days=1)
        return n

    def window(self, year):
        now = time.time()
        if self.preview:
            return now - PREVIEW_DAYS * 86400, now
        a = datetime(year, 1, 1, tzinfo=self.tz).timestamp()
        b = datetime(year + 1, 1, 1, tzinfo=self.tz).timestamp()
        return max(a, min(self.start, self.db.get("live") or self.start)), b

    # ---------- Home Assistant ----------
    async def ha(self, path, **params):
        async with self.s.get(self.api + path, headers=self.head, params=params, timeout=90) as r:
            r.raise_for_status()
            return await r.json()

    async def refresh(self):
        cfg = await self.ha("/config")
        self.tz = ZoneInfo(cfg["time_zone"])
        self.home = (cfg["longitude"], cfg["latitude"])
        states = await self.ha("/states")
        want, zones, people = self.o.get("personen") or [], [], []
        for s in states:
            e, a = s["entity_id"], s["attributes"]
            if e == "sun.sun":
                self.dark = s["state"] == "below_horizon"
            elif e.startswith("zone.") and e != "zone.home" and "latitude" in a:
                zones.append({"id": e, "name": a.get("friendly_name", e), "lon": a["longitude"], "lat": a["latitude"], "r": a.get("radius", 100) / 1000})
            elif e.startswith("person.") and (e in want if want else a.get("device_trackers")):
                people.append({"id": e, "name": a.get("friendly_name", e), "picture": a.get("entity_picture"), "state": s["state"],
                               "lon": a.get("longitude"), "lat": a.get("latitude")})
        self.zones = zones
        self.people = sorted(people, key=lambda p: want.index(p["id"]) if want else p["id"])

    async def ingest(self):
        now = time.time()
        if not self.preview and not self.db.get("live"):
            # Startschuss: Vorschau verwerfen, danach wird nie wieder gelöscht
            for t, c in (("points", "ts"), ("stays", "start"), ("moves", "start"), ("trips", "start")):
                self.db.run(f"DELETE FROM {t} WHERE {c}<?", self.start)
            for t in ("stays", "moves"):
                self.db.run(f"DELETE FROM {t}")
            self.db.put("live", self.start)
        floor = now - PREVIEW_DAYS * 86400 if self.preview else self.db.get("live")
        changed = set()
        for p in self.people:
            r = self.db.one("SELECT max(ts) t FROM points WHERE person=?", p["id"])
            a = max(floor, r["t"] or 0)
            while a < now:
                b = min(a + 86400, now)
                iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
                d = await self.ha(f"/history/period/{iso(a + 0.001)}", end_time=iso(b), filter_entity_id=p["id"], significant_changes_only="0")
                rows = []
                for s in (d[0] if d else []):
                    x = s.get("attributes") or {}
                    if x.get("latitude") is None:
                        continue
                    ts = max(datetime.fromisoformat(s["last_updated"]).timestamp(), a + 0.001)
                    rows.append((p["id"], ts, x["longitude"], x["latitude"], x.get("gps_accuracy") or 0))
                if rows:
                    self.db.many("INSERT OR IGNORE INTO points VALUES(?,?,?,?,?)", rows)
                    changed.add(p["id"])
                a = b
        anchors = [self.process(p["id"], now) for p in self.people]
        self.share(min(anchors + [now - 3 * 86400]), now)
        if changed:
            self.rev += 1

    # ---------- Auswertung ----------
    def process(self, who, now):
        last = self.db.all("SELECT start FROM stays WHERE person=? ORDER BY start DESC LIMIT 3", who)
        anchor = last[-1]["start"] if len(last) == 3 else 0
        pts = [(r["lon"], r["lat"], r["ts"], r["acc"]) for r in self.db.all("SELECT * FROM points WHERE person=? AND ts>=? ORDER BY ts", who, anchor)]
        stays, moves = geo.segment(geo.clean(pts), now)
        keep = {round(m["start"]): m["mode_user"] for m in self.db.all("SELECT start, mode_user FROM moves WHERE person=? AND start>=? AND mode_user IS NOT NULL", who, anchor)}
        srow, mrow = [], []
        for s in stays:
            home = geo.dist(self.home, (s["lon"], s["lat"])) < 0.2
            srow.append((who, s["start"], s["end"], s["lon"], s["lat"], int(home), None if home else self.place_for(s)))
        for m in moves:
            air = any("flug" in z["name"].lower() and geo.dist((z["lon"], z["lat"]), e) < z["r"] + 1 for z in self.zones for e in (m["path"][0], m["path"][-1]))
            path = [(round(p[0], 5), round(p[1], 5), round(p[2])) for p in geo.simplify(m["path"])]
            mrow.append((who, m["start"], m["end"], m["km"], geo.mode_of(m["path"], air), keep.get(round(m["start"])), json.dumps(path)))
        with self.db.db as c:
            c.execute("DELETE FROM stays WHERE person=? AND start>=?", (who, anchor))
            c.execute("DELETE FROM moves WHERE person=? AND start>=?", (who, anchor))
            c.executemany("INSERT OR REPLACE INTO stays VALUES(?,?,?,?,?,?,?)", srow)
            c.executemany("INSERT OR REPLACE INTO moves(person,start,end,km,mode,mode_user,path) VALUES(?,?,?,?,?,?,?)", mrow)
        return anchor

    def place_for(self, s):
        c = (s["lon"], s["lat"])
        z = min((z for z in self.zones if geo.dist((z["lon"], z["lat"]), c) < z["r"] + 0.06), key=lambda z: geo.dist((z["lon"], z["lat"]), c), default=None)
        if z:
            r = self.db.one("SELECT id FROM places WHERE zone=?", z["id"])
            if r:
                self.db.run("UPDATE places SET name=? WHERE id=?", z["name"], r["id"])
                return r["id"]
            return self.db.run("INSERT INTO places(zone,lon,lat,kind,name) VALUES(?,?,?,'alltag',?)", z["id"], z["lon"], z["lat"], z["name"]).lastrowid
        if s["end"] - s["start"] < PLACE_MIN:
            return None
        near = [r for r in self.db.all("SELECT id,lon,lat FROM places WHERE zone IS NULL AND abs(lat-?)<0.003 AND abs(lon-?)<0.005", s["lat"], s["lon"])]
        near = [(geo.dist(c, (r["lon"], r["lat"])), r["id"]) for r in near]
        if near and min(near)[0] < 0.18:
            return min(near)[1]
        return self.db.run("INSERT INTO places(lon,lat,kind) VALUES(?,?,'ort')", *c).lastrowid

    def share(self, since, now):
        """Gemeinsame Fahrten markieren und den dichteren Verlauf übernehmen."""
        ids = [p["id"] for p in self.people]
        data = {i: self.load(i, since - 86400, now) for i in ids}
        for i in ids:
            for m in data[i][1]:
                if m["start"] < since:
                    continue
                pals = [j for j in ids if j != i and geo.shared_with(m, *data[j])]
                best = max((b for j in pals if (b := geo.borrow(m, data[j][1]))), key=len, default=None)
                path, km = (best, geo.length(best)) if best else (m["path"], m["km"])
                self.db.run("UPDATE moves SET shared=?, path=?, km=? WHERE person=? AND start=?", json.dumps(pals), json.dumps(path), km, i, m["start"])

    def load(self, who, a, b):
        st = self.db.all("SELECT * FROM stays WHERE person=? AND end>=? AND start<? ORDER BY start", who, a, b)
        mv = self.db.all("SELECT * FROM moves WHERE person=? AND end>=? AND start<? ORDER BY start", who, a, b)
        for m in mv:
            m["path"], m["shared"], m["mode"] = json.loads(m["path"]), json.loads(m["shared"]), m["mode_user"] or m["mode"]
        return st, mv

    def selection(self, who, a, b):
        """Daten der gewählten Personen; gemeinsame Fahrten nur einmal."""
        ids = [p["id"] for p in self.people]
        sel = [who] if who in ids else ids
        per, moves = {}, []
        for n, i in enumerate(sel):
            per[i] = self.load(i, a, b)
            moves += [m for m in per[i][1] if not any(j in m["shared"] for j in sel[:n])]
        return sel, per, moves

    # ---------- Orte nachschlagen ----------
    async def lookup_some(self):
        rows = self.db.all("SELECT * FROM places WHERE done=0 AND retry<? ORDER BY id LIMIT 8", time.time())
        for p in rows:
            try:
                await self.lookup_place(p)
                self.rev += 1
            except Exception as e:  # Netzfehler: später erneut versuchen
                LOG.warning("Ort %s noch ohne Angaben: %s", p["id"], e or type(e).__name__)
                self.db.run("UPDATE places SET tries=tries+1, retry=? WHERE id=?", time.time() + min(86400, 300 * 2 ** p["tries"]), p["id"])
        if not self.db.get("home_town") and self.home:
            try:
                self.db.put("home_town", await self.town_id(*(round(x, 2) for x in self.home), media=False))
            except Exception as e:
                LOG.warning("Heimatort noch unbekannt: %s", e or type(e).__name__)

    async def town_id(self, lon, lat, media=True):
        t = await self.look.town(lon, lat)
        if not t:
            return None
        r = self.db.one("SELECT id, img, text FROM towns WHERE key=?", t["key"])
        if not r:
            i = self.db.run("INSERT INTO towns(key,name,state,state_name,country,country_name,lon,lat) VALUES(?,?,?,?,?,?,?,?)",
                            *(t[k] for k in ("key", "name", "state", "state_name", "country", "country_name", "lon", "lat"))).lastrowid
            r = {"id": i, "img": None, "text": None}
        if media and r["text"] is None:
            img, credit, link, text = await self.look.town_media(t)
            self.db.run("UPDATE towns SET img=?, credit=?, link=?, text=? WHERE id=?", img, credit, link, text, r["id"])
        return r["id"]

    async def lookup_place(self, p):
        town = await self.town_id(p["lon"], p["lat"])
        if p["zone"]:
            self.db.run("UPDATE places SET town=?, done=1 WHERE id=?", town, p["id"])
            return
        d = await self.look.reverse(round(p["lon"], 5), round(p["lat"], 5), 18)
        a = d.get("address") or {}
        near = await self.look.sights(p["lon"], p["lat"])
        spot = d.get("name") if d.get("category") not in ("highway", "building", "place", "boundary", "landuse") else None
        name = spot or a.get("suburb") or a.get("village") or a.get("road") or a.get("town") or a.get("city") or "Halt"
        self.db.run("UPDATE places SET town=?, name=?, nearby=?, done=1 WHERE id=?", town, name, json.dumps(near), p["id"])
        hit = near[0] if near and near[0]["major"] and near[0]["km"] < 0.25 else None
        if hit and self.looks_like_visit(p["id"]):
            await self.pick_sight(p["id"], hit["title"])

    def looks_like_visit(self, pid):
        """Übernachtungen und Treffen am Abend sind keine Besichtigung."""
        for s in self.db.all("SELECT start, end FROM stays WHERE place=?", pid):
            h = datetime.fromtimestamp(s["start"], self.tz).hour
            if s["end"] - s["start"] > 10 * 3600 or not 8 <= h < 19:
                return False
        return True

    async def pick_sight(self, pid, title):
        p = self.db.one("SELECT nearby FROM places WHERE id=?", pid)
        n = next((x for x in json.loads(p["nearby"]) if x["title"] == title), None) if p else None
        if not n:
            return False
        img, credit, link = await self.look.picture(n["item"], n["file"])
        self.db.run("UPDATE places SET kind='sehenswert', user_kind=NULL, user_name=NULL, name=?, text=?, img=?, credit=?, link=? WHERE id=?",
                    n["title"], n["text"], img, credit, link, pid)
        self.rev += 1
        return True

    # ---------- Ausgabe ----------
    def photos(self):
        d = defaultdict(list)
        for r in self.db.all("SELECT * FROM photos ORDER BY id DESC"):
            d[r["owner"]].append({"id": r["id"], "file": r["file"]})
        return d

    def build(self, year, who):
        a, b = self.window(year)
        now = time.time()
        sel, per, moves = self.selection(who, a, b)
        photos = self.photos()
        towns = {t["id"]: t for t in self.db.all("SELECT * FROM towns")}
        places = {p["id"]: p for p in self.db.all("SELECT * FROM places")}

        def pic(owner, row):
            own = photos.get(owner)
            if own:
                return {"img": own[0]["file"], "credit": None, "link": None}
            return {"img": row and row["img"], "credit": row and row["credit"], "link": row and row["link"]}

        # Besuche: Aufenthalte beider Personen am selben Ort zur selben Zeit zählen einmal
        visits, tvisits = defaultdict(list), defaultdict(list)
        every = sorted((s for i in sel for s in per[i][0] if s["place"]), key=lambda s: s["start"])

        def merge(lst, s):
            if lst and s["start"] <= lst[-1]["end"] + 1800:
                lst[-1]["end"] = max(lst[-1]["end"], s["end"])
                lst[-1]["who"] = sorted({*lst[-1]["who"], s["person"]})
            else:
                lst.append({"start": s["start"], "end": s["end"], "who": [s["person"]]})

        for s in every:
            merge(visits[s["place"]], s)
            p = places.get(s["place"])
            if p and p["town"] and (p["user_kind"] or p["kind"]) != "alltag" and s["end"] - s["start"] >= 1800:
                merge(tvisits[p["town"]], s)

        out = []
        for pid, v in visits.items():
            p = places[pid]
            t = towns.get(p["town"])
            out.append({"id": f"place:{pid}", "kind": p["user_kind"] or p["kind"], "name": p["user_name"] or p["name"] or "Wird bestimmt",
                        "lon": p["lon"], "lat": p["lat"], "town": t and t["name"], "text": p["text"], "hidden": bool(p["hidden"]),
                        "nearby": [n["title"] for n in json.loads(p["nearby"])][:8], "visits": v, "photos": photos.get(f"place:{pid}", []), **pic(f"place:{pid}", p)})
        for tid, v in tvisits.items():
            t = towns[tid]
            out.append({"id": f"town:{tid}", "kind": "stadt", "name": t["name"], "lon": t["lon"], "lat": t["lat"], "town": t["state_name"] if t["country"] == "DE" else t["country_name"],
                        "text": t["text"], "hidden": False, "nearby": [], "visits": v, "photos": photos.get(f"town:{tid}", []), **pic(f"town:{tid}", t)})
        out.sort(key=lambda p: -p["visits"][-1]["end"])

        ht = towns.get(self.db.get("home_town"))
        tv = [towns[t] for t in tvisits] + ([ht] if ht else [])
        regions = {"states": sorted({t["state"] for t in tv if t["country"] == "DE" and t["state"]}), "countries": sorted({t["country"] for t in tv if t["country"]})}
        names = {t["country"]: t["country_name"] for t in tv}

        journeys = self.journeys(sel, per, {(m["person"], m["start"]) for m in moves}, towns, places, photos)
        km = Counter()
        months, days = Counter(), defaultdict(float)
        for m in moves:
            km[m["mode"]] += m["km"]
            d = self.day(m["start"])
            months[d.month] += m["km"]
            days[d.isoformat()] += m["km"]
        far = max(((geo.dist(self.home, p), p) for m in moves for p in m["path"]), default=None) if self.home else None
        fartown = None
        if far:
            fartown = min(((geo.dist(far[1], (t["lon"], t["lat"])), t["name"]) for t in (towns[i] for i in tvisits)), default=None)
        fav = Counter({p["id"]: len(p["visits"]) for p in out if p["kind"] != "stadt" and not p["hidden"]}).most_common(1)
        return {
            "rev": self.rev, "year": year, "years": self.years(), "preview": self.preview, "start": self.start, "now": now, "dark": self.dark, "error": self.error,
            "home": self.home, "people": self.people, "who": who, "places": out, "trips": journeys, "regions": regions, "countryNames": names,
            "stats": {"km": round(sum(km.values())), "modes": {k: round(v) for k, v in km.items()}, "months": [round(months[i]) for i in range(1, 13)],
                      "days": {k: round(v, 1) for k, v in days.items()}, "nights": sum(t["nights"] for t in journeys),
                      "towns": len(tvisits), "sights": sum(p["kind"] == "sehenswert" and not p["hidden"] for p in out),
                      "far": far and {"km": round(far[0]), "lon": far[1][0], "lat": far[1][1], "name": fartown and fartown[0] < 25 and fartown[1] or None},
                      "fav": fav and fav[0][1] > 1 and {"id": fav[0][0], "n": fav[0][1]} or None},
        }

    def years(self):
        if self.preview:
            return []
        return list(range(self.day(time.time()).year, self.day(self.db.get("live") or self.start).year - 1, -1)) or [self.first.year]

    def journeys(self, sel, per, once, towns, places, photos):
        found = []
        for i in sel:
            for t in geo.trips(*per[i], self.home, self.o.get("reise_ab_km", 50), self.nights):
                t["who"] = [i]
                found.append(t)
        found.sort(key=lambda t: t["start"])
        merged = []
        for t in found:
            for m in merged:
                over = min(t["end"], m["end"]) - max(t["start"], m["start"])
                if over > 0.6 * min(t["end"] - t["start"], m["end"] - m["start"]) and not set(t["who"]) & set(m["who"]) and (
                        any(w in x["shared"] for w in m["who"] for x in t["moves"]) or any(w in x["shared"] for w in t["who"] for x in m["moves"])):
                    m["who"] += t["who"]
                    m["moves"] += t["moves"]
                    m["stays"] += t["stays"]
                    m["start"], m["end"] = min(m["start"], t["start"]), max(m["end"], t["end"])
                    m["nights"], m["far"], m["open"] = max(m["nights"], t["nights"]), max(m["far"], t["far"]), m["open"] or t["open"]
                    break
            else:
                merged.append(t)
        saved = self.db.all("SELECT * FROM trips")
        out = []
        for t in merged:
            t["who"].sort(key=sel.index)
            if len(t["who"]) > 1:     # gemeinsame Fahrten nur einmal
                t["moves"] = [m for m in t["moves"] if (m["person"], m["start"]) in once]
            time_in = Counter()
            for s in t["stays"]:
                p = places.get(s["place"])
                if p and p["town"]:
                    time_in[p["town"]] += s["end"] - s["start"]
            top = time_in.most_common()
            auto = towns[top[0][0]]["name"] if top else "Unterwegs"
            if len(top) > 1 and top[1][1] > 0.4 * top[0][1]:
                auto += " und " + towns[top[1][0]]["name"]
            meta = next((x for x in saved if abs(x["start"] - t["start"]) < 3600), None)
            key = f"trip:{int(meta['start'] if meta else t['start'])}"
            own = photos.get(key, [])
            pids = list(dict.fromkeys(s["place"] for s in sorted(t["stays"], key=lambda s: s["start"]) if s["place"]))
            cover = {"img": own[0]["file"], "credit": None, "link": None} if own else None
            if not cover:
                for pid in pids:
                    if photos.get(f"place:{pid}"):
                        cover = {"img": photos[f"place:{pid}"][0]["file"], "credit": None, "link": None}
                        break
            if not cover:
                rows = [places[p] for p in pids if (places[p]["user_kind"] or places[p]["kind"]) == "sehenswert" and not places[p]["hidden"]] + [towns[i] for i, _ in top]
                r = next((r for r in rows if r["img"]), None)
                cover = {"img": r["img"], "credit": r["credit"], "link": r["link"]} if r else {"img": None, "credit": None, "link": None}
            out.append({"id": key, "title": (meta and meta["title"]) or auto, "note": meta and meta["note"], "start": t["start"], "end": t["end"], "nights": t["nights"],
                        "km": round(sum(m["km"] for m in t["moves"])), "far": round(t["far"]), "open": t["open"], "who": t["who"], "photos": own, **cover,
                        "towns": [towns[i]["name"] for i, _ in top], "places": [f"place:{p}" for p in pids],
                        "moves": [[m["person"], m["start"]] for m in sorted(t["moves"], key=lambda m: m["start"])],
                        "stays": [[s["start"], s["end"], f"place:{s['place']}"] for s in sorted(t["stays"], key=lambda s: s["start"]) if s["place"]]})
        return out[::-1]

    def tracks(self, year, who):
        _, _, moves = self.selection(who, *self.window(year))
        return {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"id": f"{m['person']}|{m['start']}", "who": m["person"], "mode": m["mode"], "start": m["start"], "end": m["end"],
                                               "km": round(m["km"], 1), "shared": bool(m["shared"]), "t": [p[2] for p in m["path"]]},
             "geometry": {"type": "LineString", "coordinates": [p[:2] for p in m["path"]]}} for m in moves if len(m["path"]) > 1]}

    def heat(self, year, who):
        _, _, moves = self.selection(who, *self.window(year))
        cells = defaultdict(set)
        for m in moves:
            if m["mode"] == "flug":
                continue
            d = self.day(m["start"])
            for p, q in zip(m["path"], m["path"][1:]):
                n = max(1, int(geo.dist(p, q) / 0.15))
                if n > 200:
                    continue
                for k in range(n):
                    cells[(round((p[0] + (q[0] - p[0]) * k / n) / 0.002), round((p[1] + (q[1] - p[1]) * k / n) / 0.0013))].add((d, m["start"]))
        return [[round(x * 0.002, 4), round(y * 0.0013, 4), len(v)] for (x, y), v in cells.items()]

    def log_status(self):
        """Nur Anzahlen, keine Orte oder Koordinaten."""
        c = lambda sql: self.db.one("SELECT count(*) n FROM " + sql)["n"]
        try:
            b = self.build(self.day(time.time()).year, "alle") if self.home else None
        except Exception:
            LOG.exception("Auswertung fehlgeschlagen")
            return
        LOG.info("Status: %s, %d Personen, %d Punkte, %d Aufenthalte, %d Fahrten, %d Reisen, %d km; Orte %d von %d nachgeschlagen, %d Städte (%d mit Bild), %d Sehenswürdigkeiten",
                 "Vorschau" if self.preview else "läuft", len(self.people), c("points"), c("stays"), c("moves"), len(b["trips"]) if b else 0, b["stats"]["km"] if b else 0,
                 c("places WHERE done=1"), c("places"), c("towns"), c("towns WHERE img IS NOT NULL"), c("places WHERE kind='sehenswert'"))

    async def loop(self):
        n = 0
        while True:
            try:
                await self.refresh()
                await self.ingest()
                self.error = None
            except Exception as e:
                LOG.exception("Abruf aus Home Assistant fehlgeschlagen")
                self.error = str(e) or type(e).__name__
            else:
                await self.lookup_some()
            if n % 60 == 0 or (n < 60 and n % 5 == 0):
                self.log_status()
            n += 1
            pending = self.db.one("SELECT 1 x FROM places WHERE done=0 AND retry<?", time.time())
            await asyncio.sleep(3 if pending and not self.error else 60)
