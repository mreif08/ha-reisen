"""Holt Standorte aus Home Assistant, rechnet daraus Aufenthalte, Fahrten, Reisen und Kennzahlen."""
import asyncio
import json
import logging
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import extras, geo, texte

LOG = logging.getLogger("reisen")
PREVIEW_DAYS = 10
PLACE_MIN = 20 * 60
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]


class Engine:
    def __init__(self, store, lookup, session, options, api, token):
        self.db, self.look, self.s, self.o, self.api = store, lookup, session, options, api
        self.head = {"Authorization": f"Bearer {token}"}
        self.tz = ZoneInfo("Europe/Berlin")
        self.home, self.zones, self.people, self.dark = None, [], [], False
        self.error, self.rev, self.studio = None, 0, None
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

    async def act(self, domain, service, data):
        async with self.s.post(f"{self.api}/services/{domain}/{service}", headers=self.head, json=data, timeout=30) as r:
            r.raise_for_status()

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
            if self.studio:
                for r in self.db.all("SELECT * FROM films WHERE key='vorschau'"):
                    self.studio.remove(r, forget=True)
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
        for t in self.db.all("SELECT id, lon, lat FROM towns WHERE county IS NULL LIMIT 5"):   # aus Version 1.0
            try:
                d = await self.look.town(t["lon"], t["lat"])
                self.db.run("UPDATE towns SET county=? WHERE id=?", (d or {}).get("county") or "", t["id"])
            except Exception as e:
                LOG.warning("Landkreis noch unbekannt: %s", e or type(e).__name__)
                break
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
            i = self.db.run("INSERT INTO towns(key,name,state,state_name,country,country_name,lon,lat,county) VALUES(?,?,?,?,?,?,?,?,?)",
                            *(t[k] for k in ("key", "name", "state", "state_name", "country", "country_name", "lon", "lat", "county"))).lastrowid
            r = {"id": i, "img": None, "text": None}
        self.db.run("UPDATE towns SET county=? WHERE id=?", t["county"], r["id"])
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
        """Alle Fotos je Zuordnung; Titelbilder zuerst, sonst die neuesten."""
        d = defaultdict(list)
        for r in self.db.all("SELECT * FROM photos ORDER BY star DESC, id DESC"):
            d[r["owner"]].append({k: r[k] for k in ("id", "file", "thumb", "ts", "lon", "lat", "owner", "star", "caption")})
        return d

    def gather(self, sel, per, places):
        """Besuche: Aufenthalte mehrerer Personen am selben Ort zur selben Zeit zählen einmal."""
        visits, tvisits = defaultdict(list), defaultdict(list)

        def merge(lst, s):
            if lst and s["start"] <= lst[-1]["end"] + 1800:
                lst[-1]["end"] = max(lst[-1]["end"], s["end"])
                lst[-1]["who"] = sorted({*lst[-1]["who"], s["person"]})
            else:
                lst.append({"start": s["start"], "end": s["end"], "who": [s["person"]]})

        for s in sorted((s for i in sel for s in per[i][0] if s["place"]), key=lambda s: s["start"]):
            merge(visits[s["place"]], s)
            p = places.get(s["place"])
            if p and p["town"] and (p["user_kind"] or p["kind"]) != "alltag" and s["end"] - s["start"] >= 1800:
                merge(tvisits[p["town"]], s)
        return visits, tvisits

    def build(self, year, who, period=None):
        a, b = (period["a"], period["b"]) if period else self.window(year)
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

        visits, tvisits = self.gather(sel, per, places)
        ids = [p["id"] for p in self.people]
        journeys = self.journeys(sel, per, {(m["person"], m["start"]) for m in moves}, towns, places, photos)
        kids = self.kid_rules()
        for pid, v in visits.items():
            for x in v:
                x["id"] = f"visit:{pid}:{int(x['start'])}"
                x["kids"] = self.visit_kids(kids, pid, x, journeys, ids)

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

        self.caption(journeys, out, photos, a, b)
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
            "films": [{"id": f["id"], "file": f["file"], "name": f["name"], "mb": max(1, round(f["size"] / 1e6))} for f in self.db.all("SELECT * FROM films WHERE year=? AND key IS NULL ORDER BY id DESC", year)],
            **(self.film_state(year) if not period else self.fresh(period)),
            "kids": [k["name"] for k in self.kids()], "firsts": self.firsts(), "questions": self.questions(journeys, out) if self.kids() else [],
            "notes": self.notes(), "relations": list(texte.RELATIONS), "hosts": self.hosts(journeys, out),
            "photos": sorted((f for l in photos.values() for f in l if f["ts"] and a <= f["ts"] < b), key=lambda f: -f["ts"]), **self.collection(journeys),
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
        saved, rules = self.db.all("SELECT * FROM trips"), self.kid_rules()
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
            inside = {f"place:{s['place']}" for s in t["stays"]} | {f"town:{i}" for i in time_in} | {"frei"}
            own = photos.get(key, []) + [f for o in inside for f in photos.get(o, []) if f["ts"] and t["start"] - 1800 <= f["ts"] <= t["end"] + 1800]
            own.sort(key=lambda f: (-f["star"], f["ts"] or 0))
            pids = list(dict.fromkeys(s["place"] for s in sorted(t["stays"], key=lambda s: s["start"]) if s["place"]))
            cover = {"img": own[0]["file"], "credit": None, "link": None} if own else None
            if not cover:
                rows = [places[p] for p in pids if (places[p]["user_kind"] or places[p]["kind"]) == "sehenswert" and not places[p]["hidden"]] + [towns[i] for i, _ in top]
                r = next((r for r in rows if r["img"]), None)
                cover = {"img": r["img"], "credit": r["credit"], "link": r["link"]} if r else {"img": None, "credit": None, "link": None}
            over = {k["name"]: self.rule(rules, "trip", 0, t["start"], k["name"]) for k in self.kids()}
            out.append({"id": key, "days": self.trip_days(t), "kids": {c: extras.present(t["who"], [p["id"] for p in self.people], v) for c, v in over.items()},
                        "title": (meta and meta["title"]) or auto, "note": meta and meta["note"], "start": t["start"], "end": t["end"], "nights": t["nights"],
                        "km": round(sum(m["km"] for m in t["moves"])), "far": round(t["far"]), "open": t["open"], "who": t["who"], "photos": own, **cover,
                        "towns": [towns[i]["name"] for i, _ in top], "places": [f"place:{p}" for p in pids],
                        "moves": [[m["person"], m["start"]] for m in sorted(t["moves"], key=lambda m: m["start"])],
                        "stays": [[s["start"], s["end"], f"place:{s['place']}"] for s in sorted(t["stays"], key=lambda s: s["start"]) if s["place"]]})
        return out[::-1]

    # ---------- Zeiträume für Filme ----------
    def periods(self, now):
        """Alle Reisen, Monate und Jahre seit dem Start: [{key, kind, label, file, a, b, done}], neueste zuerst."""
        if self.preview:
            return [{"key": "vorschau", "kind": "vorschau", "label": "Vorschau", "file": "Reisen Vorschau", "a": now - PREVIEW_DAYS * 86400, "b": now, "done": True}]
        a, moves, _, _, _, _, trips = self.everything()
        out = [{"key": "reise:" + t["id"][5:], "kind": "reise", "label": t["title"], "file": f"Reise {t['title']} {self.day(t['start']).isoformat()}",
                "a": t["start"], "b": t["end"], "done": not t["open"] and now - t["end"] > 20 * 3600} for t in trips]
        days = {self.day(m["start"]) for m in moves}
        for y, m in {(d.year, d.month) for d in days}:
            s, e = (datetime(y + (m + k - 1) // 12, (m + k - 1) % 12 + 1, 1, tzinfo=self.tz).timestamp() for k in (0, 1))
            out.append({"key": f"monat:{y}-{m:02d}", "kind": "monat", "label": f"{MONTHS[m - 1]} {y}", "file": f"Reisen {y}-{m:02d} {MONTHS[m - 1]}", "a": max(s, a), "b": e, "done": now > e + 3 * 3600})
        for y in {d.year for d in days}:
            s, e = (datetime(y + k, 1, 1, tzinfo=self.tz).timestamp() for k in (0, 1))
            out.append({"key": f"jahr:{y}", "kind": "jahr", "label": str(y), "file": f"Reisejahr {y}", "a": max(s, a), "b": e, "done": now > e + 6 * 3600})
        return sorted(out, key=lambda p: -p["b"])

    def period(self, key):
        def same(p):
            return p["key"] == key or key.startswith("reise:") and p["kind"] == "reise" and abs(int(p["key"][6:]) - int(key[6:])) < 3600
        return next((p for p in self.periods(time.time()) if same(p)), None)

    def film_state(self, year):
        rows = self.db.all("SELECT id, key, file, name, label, poster, size, secs, start, created, alt, alt_size, coalesce(fmt,'hoch') fmt, exported IS NOT NULL AND exported = file || '|' || coalesce(alt,'') shared FROM films WHERE key IS NOT NULL AND hidden=0 AND year=? ORDER BY start DESC, secs", year)
        return {"clips": [{**r, "mb": max(1, round(r["size"] / 1e6))} for r in rows], "studio": self.studio.status() if self.studio else None,
                "asks": [self.studio.check(k) for k in self.studio.questions()[:2]] if self.studio else [],
                "periods": [{"key": p["key"], "label": p["label"], "kind": p["kind"]} for p in self.periods(time.time()) if self.preview or self.day(p["b"] - 1).year == year]}

    def fresh(self, p):
        """Was in diesem Zeitraum neu dazukam."""
        before, after = self.counts(p["a"]), self.counts(p["b"])
        old = {b["key"]: b["level"] for b in extras.badges(before)}
        return {"period": {k: p[k] for k in ("key", "kind", "label", "a", "b")},
                "fresh": {"badges": [b for b in extras.badges(after) if b["level"] > old[b["key"]]], "states": sorted(after["_states"] - before["_states"])}}

    def tracks(self, year, who, period=None):
        _, _, moves = self.selection(who, *((period["a"], period["b"]) if period else self.window(year)))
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

    # ---------- Kinder ----------
    def kids(self):
        return [k for k in self.o.get("kinder") or [] if k.get("name")]

    def kid_rules(self):
        return self.db.all("SELECT * FROM kids")

    @staticmethod
    def rule(rules, kind, ref, start, child):
        r = next((r for r in rules if r["kind"] == kind and r["ref"] == ref and r["child"] == child and abs(r["start"] - start) < 3600), None)
        return r and r["val"]

    def visit_kids(self, rules, pid, v, journeys, everyone):
        trip = next((t for t in journeys if t["start"] <= v["start"] + 60 and v["end"] <= t["end"] + 60 and set(v["who"]) & set(t["who"])), None)
        out = {}
        for k in self.kids():
            r = self.rule(rules, "visit", pid, v["start"], k["name"])
            if r is None and trip:
                r = self.rule(rules, "trip", 0, trip["start"], k["name"])
            out[k["name"]] = extras.present(v["who"], everyone, r)
        return out

    def set_kid(self, ident, child, val):
        kind, *rest = ident.split(":")
        ref, start = (int(rest[0]), float(rest[1])) if kind == "visit" else (0, float(rest[0]))
        self.db.run("DELETE FROM kids WHERE kind=? AND ref=? AND child=? AND abs(start-?)<3600", kind, ref, child, start)
        if val is not None:
            self.db.run("INSERT INTO kids VALUES(?,?,?,?,?)", kind, ref, start, child, int(val))

    def questions(self, journeys, places):
        """Höchstens drei offene Fragen, ob die Kinder dabei waren."""
        q = [{"id": t["id"], "title": t["title"], "start": t["start"], "kids": t["kids"]} for t in journeys if None in t["kids"].values() and not t["open"]]
        for p in places:
            if p["kind"] == "sehenswert" and not p["hidden"]:
                q += [{"id": v["id"], "title": p["name"], "start": v["start"], "kids": v["kids"]} for v in p["visits"]
                      if None in v["kids"].values() and not any(t["start"] <= v["start"] <= t["end"] for t in journeys)]
        return sorted(q, key=lambda x: -x["start"])[:3]

    # ---------- Notizbuch und Bildtexte ----------
    def notes(self):
        """Einträge mit lesbarem Ort; Ortsnamen folgen Umbenennungen."""
        out = []
        for n in self.db.all("SELECT * FROM notes WHERE kind != 'nix' ORDER BY id DESC"):
            where = None
            if n["place"]:
                t, i = n["place"].split(":")
                r = self.db.one("SELECT coalesce(user_name, name) name FROM places WHERE id=?" if t == "place" else "SELECT name FROM towns WHERE id=?", int(i))
                where = r and r["name"]
            out.append({**n, "where": where})
        return out

    def notes_for(self, notes, pid, tid, day):
        """Passende Einträge, der genaueste zuerst: Ort vor Stadt vor 'überall'."""
        d, hit = day.isoformat(), []
        for n in notes:
            if (n["von"] and d < n["von"]) or (n["bis"] and d > n["bis"]):
                continue
            rank = 0 if pid and n["place"] == f"place:{pid}" else 1 if tid and n["place"] == f"town:{tid}" else 2 if not n["place"] and n["von"] else None
            if rank is not None:
                hit.append((rank, n))
        return [n for _, n in sorted(hit, key=lambda x: x[0])]

    def hosts(self, journeys, places):
        """Übernachtungsorte, zu denen das Notizbuch noch nichts weiß (höchstens eine Frage)."""
        known = {r["place"] for r in self.db.all("SELECT place FROM notes WHERE place IS NOT NULL")}
        by = {p["id"]: p for p in places}
        for t in journeys:
            for a, b, pid in t["stays"]:
                p = by.get(pid)
                if not p or p["kind"] != "ort" or not self.nights(a, b) or pid in known:
                    continue
                r = self.db.one("SELECT town FROM places WHERE id=?", int(pid[6:]))
                if r and f"town:{r['town']}" in known:
                    continue
                return [{"place": pid, "town": r and r["town"] and f"town:{r['town']}", "name": p["name"], "city": p["town"], "nights": self.nights(a, b)}]
        return []

    def caption(self, journeys, places, photos, a, b):
        """Schreibt jedem Foto seinen Text ('text') und den Vorschlag der App ('auto')."""
        shots = sorted((f for l in photos.values() for f in l if f["ts"] and a <= f["ts"] < b), key=lambda f: f["ts"])
        notes, kids, towns = self.notes(), self.kids(), {t["name"]: t for t in self.db.all("SELECT * FROM towns")}
        raw = {f"place:{p['id']}": p for p in self.db.all("SELECT * FROM places")}
        by, ctx = {p["id"]: p for p in places}, []
        sure = [f for f in self.firsts() if f["sure"]] if kids and shots else []
        for t in journeys:       # Anlass der Reise für die Filmkarte
            t["why"] = next((x for s in t["stays"] for n in self.notes_for(notes, int(s[2][6:]), raw[s[2]]["town"], self.day(s[0]))
                             if (x := n["text"] if n["kind"] == "anlass" else f"Zu Besuch bei {texte.host(n)}" if n["kind"] == "person" and texte.host(n) else None)), None)
        arrived = set()
        for f in shots:
            t = next((t for t in journeys if t["start"] - 1800 <= f["ts"] <= t["end"] + 1800), None)
            day, hour = self.day(f["ts"]), datetime.fromtimestamp(f["ts"], self.tz).hour
            p, r = by.get(f["owner"]), raw.get(f["owner"])
            tid = r["town"] if r else int(f["owner"][5:]) if f["owner"].startswith("town:") else None
            town = next((x["name"] for x in towns.values() if x["id"] == tid), None)
            v = next((v for v in (p or {}).get("visits", []) if v["start"] - 1800 <= f["ts"] <= v["end"] + 1800), None)
            on = [k for k, yes in (v.get("kids") if v and v.get("kids") else t["kids"] if t else {}).items() if yes]
            first = {}
            for x in sure:
                if self.day(x["ts"]) == day and x["owner"] in (f["owner"], f"town:{tid}", t and t["id"]):
                    first.setdefault(x["title"], []).append(x["child"])
            group = t["id"] if t else f"{day.year}-{day.month}"
            here = [s[0] for s in t["stays"] if by.get(s[2]) and raw[s[2]]["town"] == tid] if t and tid else []
            new = bool(here and f["ts"] - min(here) < 12 * 3600 and (group, town) not in arrived and town in t["towns"][:2])
            arrived.add((group, town))
            before = t and not town and t["towns"] and f["ts"] < min((s[0] for s in t["stays"] if by.get(s[2]) and by[s[2]]["town"] == t["towns"][0]), default=0)
            year = [x for x in (p or {}).get("visits", []) if self.day(x["start"]).year == day.year and x["start"] <= f["ts"]]
            ctx.append({"id": f["id"], "group": group, "town": town, "place": p and p["name"], "kind": p and p["kind"], "about": p and p["text"], "born": kids, "kids": on, "day": day, "hour": hour,
                        "notes": self.notes_for(notes, r and r["id"], tid, day), "firsts": [{"title": k, "kids": c} for k, c in first.items()], "visit_no": len(year),
                        "arrival": new, "last": bool(t and not t["open"] and t["nights"] and day == self.day(t["end"])), "heading": t["towns"][0] if before else None,
                        "weather": next((d["weather"] for d in t["days"] if d["day"] == day.isoformat()), None) if t else None})
        auto = texte.assign(ctx)
        for f in shots:
            f["auto"] = auto.get(f["id"])
            f["text"] = f["auto"] if f["caption"] is None else f["caption"] or None      # leer = bewusst ohne Text

    # ---------- Wetter ----------
    def trip_days(self, t):
        """Je Reisetag der Ort mit dem längsten Aufenthalt zwischen 8 und 20 Uhr und dessen Wetter."""
        out, d = [], self.day(t["start"])
        while d <= self.day(min(t["end"], time.time())):
            a = datetime(d.year, d.month, d.day, 8, tzinfo=self.tz).timestamp()
            b = a + 12 * 3600
            best = max(((min(s["end"], b) - max(s["start"], a), s["lon"], s["lat"]) for s in t["stays"]), default=None)
            if not best or best[0] <= 0:
                pts = [p for m in t["moves"] for p in m["path"] if self.day(p[2]) == d]
                best = (1, *pts[len(pts) // 2][:2]) if pts else None
            if best:
                lat, lon = round(best[2], 1), round(best[1], 1)
                r = self.db.one("SELECT data FROM weather WHERE day=? AND lat=? AND lon=?", d.isoformat(), lat, lon)
                out.append({"day": d.isoformat(), "lat": lat, "lon": lon, "weather": r and json.loads(r["data"])})
            d += timedelta(days=1)
        return out

    async def weather_some(self):
        """Fehlende Tage holen; Werte der letzten zwei Tage gelten als vorläufig und werden später ersetzt."""
        if time.time() < getattr(self, "weather_wait", 0):
            return
        now = time.time()
        a = now - PREVIEW_DAYS * 86400 if self.preview else self.db.get("live")
        sel, per, moves = self.selection("alle", a, now)
        towns, places = {t["id"]: t for t in self.db.all("SELECT * FROM towns")}, {p["id"]: p for p in self.db.all("SELECT * FROM places")}
        need, today = defaultdict(list), self.day(now)
        final = {(r["day"], r["lat"], r["lon"]) for r in self.db.all("SELECT day, lat, lon FROM weather WHERE final=1")}
        for t in self.journeys(sel, per, {(m["person"], m["start"]) for m in moves}, towns, places, {}):
            for d in t["days"]:
                if (d["day"], d["lat"], d["lon"]) not in final:
                    need[(d["lat"], d["lon"])].append(d["day"])
        for (lat, lon), days in list(need.items())[:20]:
            old = [d for d in days if (today - date.fromisoformat(d)).days > 80]
            for part, archive in ((old, True), ([d for d in days if d not in old], False)):
                if not part:
                    continue
                try:
                    got = await self.look.weather(lat, lon, min(part), max(part), archive)
                except Exception as e:
                    LOG.warning("Wetter noch nicht verfügbar: %s", e or type(e).__name__)
                    self.weather_wait = now + 3600
                    return
                for d in part:
                    if d in got and got[d]["code"] is not None:
                        self.db.run("INSERT OR REPLACE INTO weather VALUES(?,?,?,?,?)", d, lat, lon, int((today - date.fromisoformat(d)).days > 2), json.dumps(got[d]))
                self.rev += 1
        self.weather_wait = now + 3 * 3600 if need else now + 600

    # ---------- Fotos ----------
    def locate(self, ts, lon, lat, who):
        """Wo ein Foto entstand: (Zuordnung, Beschriftung, lon, lat). Zuordnung None = nicht übernehmen."""
        a, b = (time.time() - PREVIEW_DAYS * 86400, time.time() + 60) if self.preview else (self.db.get("live"), time.time() + 60)
        if not a <= ts < b:
            return None, "vorher", None, None
        ids = [p["id"] for p in self.people]
        order = [who] + [i for i in ids if i != who] if who in ids else ids
        places = {p["id"]: p for p in self.db.all("SELECT * FROM places")}
        gps = (lon, lat) if lon is not None and lat is not None else None
        for i in order:
            st, mv = self.load(i, ts - 3600, ts + 3600)
            for s in st:
                if not s["start"] - 300 <= ts <= s["end"] + 300 or gps and geo.dist(gps, (s["lon"], s["lat"])) > 1:
                    continue
                if s["home"]:
                    return None, "zuhause", None, None
                pos = gps or (s["lon"], s["lat"])
                p = places.get(s["place"])
                if p:
                    t = self.db.one("SELECT name FROM towns WHERE id=?", p["town"])
                    label = p["user_name"] or p["name"] or "Unbekannter Halt"
                    return f"place:{p['id']}", label + (f", {t['name']}" if t and t["name"] != label else ""), *pos
                return "frei", "Unterwegs", *pos
            pos = geo.track_position([], mv, ts)
            if pos and not gps:
                return "frei", "Unterwegs", *pos
        if gps:
            return (None, "zuhause", None, None) if geo.dist(gps, self.home) < 0.3 else ("frei", "Unterwegs", *gps)
        return None, "unklar", None, None

    def shot_time(self, d):
        """Aufnahmezeit aus {local, offset} oder {utc}; ohne Zeitzone gilt die von Home Assistant."""
        try:
            if d.get("utc"):
                return datetime.fromisoformat(d["utc"]).replace(tzinfo=timezone.utc).timestamp()
            t = datetime.fromisoformat(d["local"] + (d.get("offset") or ""))
            return (t if t.tzinfo else t.replace(tzinfo=self.tz)).timestamp()
        except (KeyError, TypeError, ValueError):
            return None

    def plan(self, items, who):
        have = {r["src"] for r in self.db.all("SELECT src FROM photos WHERE src IS NOT NULL")}
        out = []
        for d in items[:2000]:
            ts = self.shot_time(d)
            if d.get("src") in have:
                out.append({"why": "doppelt"})
            elif ts is None:
                out.append({"why": "ohne_datum"})
            else:
                owner, label, lon, lat = self.locate(ts, d.get("lon"), d.get("lat"), who)
                out.append({"owner": owner, "label": label, "ts": ts, "lon": lon, "lat": lat} if owner else {"why": label})
        return out

    # ---------- Sammlung: Abzeichen, Rekorde, erste Male (über alle Jahre) ----------
    def everything(self):
        """Gesamtdaten seit dem Start, zwischengespeichert bis sich etwas ändert."""
        key = (self.rev, int(time.time() // 600), self.preview)
        if getattr(self, "_all", (None,))[0] != key:
            a = time.time() - PREVIEW_DAYS * 86400 if self.preview else (self.db.get("live") or self.start)
            sel, per, moves = self.selection("alle", a, time.time())
            towns = {t["id"]: t for t in self.db.all("SELECT * FROM towns")}
            places = {p["id"]: p for p in self.db.all("SELECT * FROM places")}
            visits, tvisits = self.gather(sel, per, places)
            trips = self.journeys(sel, per, {(m["person"], m["start"]) for m in moves}, towns, places, {})
            self._all = (key, (a, moves, towns, places, visits, tvisits, trips))
        return self._all[1]

    def counts(self, until=None):
        """Zählerstände der Abzeichen, auf Wunsch zu einem früheren Zeitpunkt."""
        a, moves, towns, places, visits, tvisits, trips = self.everything()
        if until:
            moves = [m for m in moves if m["start"] < until]
            visits, tvisits = ({k: v for k, v in d.items() if v[0]["start"] < until} for d in (visits, tvisits))
            trips = [t for t in trips if t["start"] < until]
        end = until or time.time() + 86400
        ht = towns.get(self.db.get("home_town"))
        c = Counter(km=sum(m["km"] for m in moves), orte=len(tvisits), naechte=sum(self.nights(t["start"], min(t["end"], end)) for t in trips), flug=sum(m["mode"] == "flug" for m in moves),
                    fotos=self.db.one("SELECT count(*) n FROM photos WHERE (ts IS NULL AND created<?) OR (ts>=? AND ts<?)", end, a, end)["n"])
        seen = [towns[i] for i in tvisits] + ([ht] if ht else [])
        c["laender"] = len({t["country"] for t in seen if t["country"]})
        c["bundesland"] = len({t["state"] for t in seen if t["country"] == "DE" and t["state"]})
        for pid in visits:
            p = places[pid]
            if (p["user_kind"] or p["kind"]) == "sehenswert" and not p["hidden"]:
                c.update(extras.tags(p["user_name"] or p["name"], p["text"]))
        last = self.day(end).isoformat()
        for d in {(d["day"], d["lat"], d["lon"]): d for t in trips for d in t["days"]}.values():
            if d["day"] < last or not until:
                c.update(extras.day_kind(d["weather"]))
        c["_states"] = {t["state"] for t in seen if t["country"] == "DE" and t["state"]}
        return c

    def collection(self, _):
        a, moves, towns, places, visits, tvisits, trips = self.everything()
        out = extras.badges(self.counts())
        want = self.o.get("kreise") or []
        area = None
        if want:
            got = {places[pid]["town"] for pid in visits} | {self.db.get("home_town")}
            norm = lambda n: (n or "").lower().replace("landkreis ", "").replace("stadt ", "").strip()
            have = {norm(towns[t]["county"]) if "landkreis" in (towns[t]["county"] or "").lower() else "stadt " + norm(towns[t]["county"]) for t in got if t in towns}
            items = [{"name": k, "on": (("stadt " + norm(k)) if k.lower().startswith("stadt ") else norm(k)) in have} for k in want]
            area = {"title": self.o.get("sammelgebiet") or "Landkreise", "items": items}
        pts = [(p, m) for m in moves for p in m["path"]]
        rec = []
        if pts:
            names = [(t["lon"], t["lat"], t["name"]) for t in towns.values()]
            for title, f in (("Nördlichster Punkt", lambda p: p[1]), ("Südlichster Punkt", lambda p: -p[1]), ("Östlichster Punkt", lambda p: p[0]), ("Westlichster Punkt", lambda p: -p[0])):
                p = max(pts, key=lambda x: f(x[0]))[0]
                near = min(((geo.dist(p, n), n[2]) for n in names), default=(99, None))
                rec.append({"title": title, "lon": p[0], "lat": p[1], "ts": p[2], "name": near[1] if near[0] < 20 else None})
        return {"badges": out, "area": area, "records": rec}

    def firsts(self):
        """Vorschläge aus Besuchen plus eigene Einträge. Je Kind und Anlass zählt der früheste."""
        kids = self.kids()
        if not kids:
            return []
        a, moves, towns, places, visits, tvisits, trips = self.everything()
        saved = {r["key"]: r for r in self.db.all("SELECT * FROM firsts")}
        ht = towns.get(self.db.get("home_town")) or {}
        rules, everyone = self.kid_rules(), [p["id"] for p in self.people]
        found = {}
        LABEL = {"burg": "Erste Burg", "museum": "Erstes Museum", "tiere": "Zum ersten Mal im Zoo oder Tierpark", "berg": "Erster Ausflug auf den Berg", "wasser": "Zum ersten Mal am See oder im Bad",
                 "park": "Erster Freizeitpark", "bahn": "Erste besondere Bahnfahrt"}

        def add(child, cat, title, ts, owner):
            k = f"{child}|{cat}"
            if k not in found or ts < found[k]["ts"]:
                found[k] = {"key": k, "child": child, "title": title, "ts": ts, "owner": owner}

        for pid, vs in visits.items():
            p = places[pid]
            t = towns.get(p["town"]) or {}
            kind = p["user_kind"] or p["kind"]
            for v in vs:
                here = [c for c, on in self.visit_kids(rules, pid, v, trips, everyone).items() if on]
                for c in here:
                    o = f"place:{pid}"
                    if kind == "sehenswert" and not p["hidden"]:
                        for g in extras.tags(p["user_name"] or p["name"], p["text"]) & LABEL.keys():
                            add(c, g, LABEL[g], v["start"], o)
                    if kind != "alltag" and v["end"] - v["start"] >= 1800:
                        if t.get("country") and ht.get("country") and t["country"] != ht["country"]:
                            add(c, "land-" + t["country"], f"Zum ersten Mal in {t['country_name']}", v["start"], f"town:{p['town']}")
                        elif t.get("state") and ht.get("state") and t["state"] != ht["state"]:
                            add(c, "bl-" + t["state"], f"Zum ersten Mal in {t['state_name']}", v["start"], f"town:{p['town']}")
                        if extras.by_sea(t.get("text")):
                            add(c, "meer", "Zum ersten Mal am Meer", v["start"], f"town:{p['town']}")
        for t in trips:
            for c, on in t["kids"].items():
                if on:
                    if t["nights"]:
                        add(c, "nacht", "Erste Reise mit Übernachtung", t["start"], t["id"])
                    for m in moves:
                        if m["mode"] in ("flug", "schiff", "bahn") and [m["person"], m["start"]] in t["moves"]:
                            add(c, m["mode"], {"flug": "Erster Flug", "schiff": "Erste Schifffahrt", "bahn": "Erste Zugfahrt"}[m["mode"]], m["start"], t["id"])
        born = {k["name"]: k.get("geburtstag") for k in kids}
        photos = self.photos()
        out = []
        for f in list(found.values()) + [r for r in saved.values() if r["key"].startswith("eigen|")]:
            r = saved.get(f["key"])
            if r and r["status"] == "nein" or f["child"] not in born or f["ts"] < a - 86400 * (366 * 5 if f["key"].startswith("eigen|") else 0):
                continue
            if r and r["status"] == "ja":
                f = {**f, "title": r["title"] or f["title"], "ts": r["ts"] or f["ts"], "owner": r["owner"] or f["owner"]}   # bestätigt bleibt, wie es war
            day = self.day(f["ts"])
            try:
                old = extras.age(born[f["child"]], day) if born[f["child"]] else None
            except ValueError:
                old = None
            own = [x for x in photos.get(f["owner"], []) if x["ts"] is None or self.day(x["ts"]) == day]
            row = None
            if (f["owner"] or "").startswith(("place:", "town:")):
                row = (places if f["owner"][0] == "p" else towns).get(int(f["owner"].split(":")[1]))
            name = row and (row.get("user_name") or row["name"])
            out.append({"key": f["key"], "child": f["child"], "title": f["title"], "ts": f["ts"], "owner": f["owner"], "age": old, "sure": bool(r and r["status"] == "ja"),
                        "place": name, "img": own[0]["file"] if own else row and row["img"], "own": bool(own)})
        return sorted(out, key=lambda f: -f["ts"])

    def confirm_first(self, key, status):
        f = next((x for x in self.firsts() if x["key"] == key), None)
        if f:
            self.db.run("INSERT OR REPLACE INTO firsts VALUES(?,?,?,?,?,?)", key, f["child"], f["title"], f["ts"], f["owner"], status)
        return bool(f)

    def log_status(self):
        """Nur Anzahlen, keine Orte oder Koordinaten."""
        c = lambda sql: self.db.one("SELECT count(*) n FROM " + sql)["n"]
        try:
            b = self.build(self.day(time.time()).year, "alle") if self.home else None
        except Exception:
            LOG.exception("Auswertung fehlgeschlagen")
            return
        LOG.info("Status: %s, %d Personen, %d Punkte, %d Aufenthalte, %d Fahrten, %d Reisen, %d km; Orte %d von %d nachgeschlagen, %d Städte (%d mit Bild), %d Sehenswürdigkeiten; Wetter %d Tage, %d Fotos, %d Kinder, %d erste Male, %d Abzeichen",
                 "Vorschau" if self.preview else "läuft", len(self.people), c("points"), c("stays"), c("moves"), len(b["trips"]) if b else 0, b["stats"]["km"] if b else 0,
                 c("places WHERE done=1"), c("places"), c("towns"), c("towns WHERE img IS NOT NULL"), c("places WHERE kind='sehenswert'"),
                 c("weather"), c("photos"), len(self.kids()), len(b["firsts"]) if b else 0, sum(x["level"] > 0 for x in b["badges"]) if b else 0)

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
                try:
                    await self.weather_some()
                except Exception:
                    LOG.exception("Wetterabruf fehlgeschlagen")
            if n % 60 == 0 or (n < 60 and n % 5 == 0):
                self.log_status()
            n += 1
            pending = self.db.one("SELECT 1 x FROM places WHERE done=0 AND retry<?", time.time())
            await asyncio.sleep(3 if pending and not self.error else 60)
