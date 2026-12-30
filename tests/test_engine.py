import asyncio, json, sys, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "reisen"))
from datetime import date, timedelta
from app.engine import Engine
from app.store import Store
from app.lookup import rate_sights

HOME = (11.0, 50.0)

def engine(tmp_path, start, now):
    e = Engine(Store(tmp_path / "x.db"), None, None, {"start": start}, "", "")
    e.home, e.people = HOME, [{"id": "person.a"}, {"id": "person.b"}]
    calls = []
    async def ha(path, **q):
        calls.append(path)
        t = now - 86400
        rows = [(*HOME, t), (*HOME, t + 3600)] + [(11 + i / 60, 50, t + 3600 + i * 60) for i in range(61)] + [(12, 50, t + 7200 + k * 900) for k in range(1, 60)]
        if q["filter_entity_id"] == "person.b":
            rows = rows[::7]
        from datetime import datetime, timezone
        a, b = (datetime.fromisoformat(x).timestamp() for x in (path.rsplit("/", 1)[1], q["end_time"]))
        return [[{"last_updated": datetime.fromtimestamp(x[2], timezone.utc).isoformat(), "attributes": {"longitude": x[0], "latitude": x[1], "gps_accuracy": 10}} for x in rows if a <= x[2] < b]]
    e.ha = ha
    return e

def test_preview_then_live_starts_at_zero(tmp_path, monkeypatch):
    now = time.time()
    e = engine(tmp_path, (date.today() + timedelta(days=2)).isoformat(), now)
    asyncio.run(e.ingest())
    s = e.build(e.first.year, "alle")
    assert s["preview"] and len(s["trips"]) == 1 and 70 <= s["stats"]["km"] <= 75      # gemeinsam nur einmal gezählt
    assert s["trips"][0]["who"] == ["person.a", "person.b"] and s["trips"][0]["open"]
    assert e.build(e.first.year, "person.b")["stats"]["km"] >= 70
    asyncio.run(e.ingest())                                                          # wiederholbar
    assert e.build(e.first.year, "alle")["stats"]["km"] == s["stats"]["km"]
    # Startzeitpunkt erreicht
    monkeypatch.setattr(time, "time", lambda: e.start + 60)
    asyncio.run(e.ingest())
    s = e.build(e.first.year, "alle")
    assert not s["preview"] and s["stats"]["km"] == 0 and s["trips"] == []
    e.db.run("INSERT INTO points VALUES('person.a',?,11,50,5)", e.start + 70)
    e.first = e.first + timedelta(days=400)                                           # spätere Änderung löscht nichts mehr
    asyncio.run(e.ingest())
    assert e.db.one("SELECT count(*) n FROM points")["n"] >= 1

def test_nights(tmp_path):
    e = engine(tmp_path, "2027-01-01", 0)
    d = lambda *a: __import__("datetime").datetime(*a, tzinfo=e.tz).timestamp()
    assert e.nights(d(2027, 3, 26, 10), d(2027, 3, 29, 20)) == 3        # mit Zeitumstellung
    assert e.nights(d(2027, 3, 26, 8), d(2027, 3, 26, 22)) == 0

def test_sights():
    pg = lambda t, d, lat: {"title": t, "description": d, "coordinates": [{"lat": lat, "lon": 11}]}
    r = rate_sights([pg("Dorfkirche X", "Kirchengebäude", 50), pg("Plassenburg", "Burg in Kulmbach", 50.001), pg("Burgdorf", "Ortsteil von Y", 50), pg("Ohne", "", 50)], 11, 50)
    assert [x["title"] for x in r] == ["Plassenburg", "Dorfkirche X"] and r[0]["major"] and not r[1]["major"]

def test_photos_kids_firsts_weather(tmp_path, monkeypatch):
    now = time.time()
    e = engine(tmp_path, (date.today() + timedelta(days=2)).isoformat(), now)
    e.o["kinder"] = [{"name": "Mia", "geburtstag": "2024-10-10"}]
    asyncio.run(e.ingest())
    ht = e.db.run("INSERT INTO towns(key,name,state,state_name,country,country_name,lon,lat,county) VALUES('h','Heim','DE-TH','Thüringen','DE','Deutschland',11,50,'Kreis H')").lastrowid
    t = e.db.run("INSERT INTO towns(key,name,state,state_name,country,country_name,lon,lat,text,county) VALUES('x','Ziel','DE-NI','Niedersachsen','DE','Deutschland',12,50,'Ziel ist ein Seebad an der Nordsee.','Landkreis Ziel')").lastrowid
    e.db.put("home_town", ht)
    e.db.run("UPDATE places SET town=?, done=1, kind='sehenswert', name='Schloss Ziel', text='Schloss Ziel ist ein Museum.'", t)
    e.rev += 1
    class W:
        async def weather(self, lat, lon, a, b, archive):
            assert abs(lat - 50) < .06 and not archive
            d, out = date.fromisoformat(a), {}
            while d <= date.fromisoformat(b):
                out[d.isoformat()] = {"code": 0, "max": 28.0, "min": 12.0, "rain": 4.0, "snow": 0}; d += timedelta(days=1)
            return out
    e.look = W()
    asyncio.run(e.weather_some())
    s = e.build(e.first.year, "alle")
    trip = s["trips"][0]
    assert trip["days"] and trip["days"][0]["weather"]["max"] == 28 and trip["kids"] == {"Mia": True} and s["questions"] == []
    f = {x["key"]: x for x in s["firsts"]}
    assert {"Mia|burg", "Mia|museum", "Mia|meer", "Mia|bl-DE-NI", "Mia|nacht"} <= set(f) and not f["Mia|burg"]["sure"] and f["Mia|burg"]["age"].startswith("2 Jahr")
    got = {b["key"]: b for b in s["badges"]}
    assert got["burg"]["level"] == 1 and got["sonne"]["n"] >= 1 and got["bundesland"]["n"] == 2
    # Kind war nicht dabei: Vorschläge verschwinden, bestätigte und abgelehnte bleiben entschieden
    e.set_kid(trip["id"], "Mia", False); e.rev += 1
    assert e.build(e.first.year, "alle")["trips"][0]["kids"] == {"Mia": False} and e.firsts() == []
    e.set_kid(trip["id"], "Mia", None); e.rev += 1
    assert e.confirm_first("Mia|burg", "nein") and e.confirm_first("Mia|meer", "ja"); e.rev += 1
    f = {x["key"]: x for x in e.firsts()}
    assert "Mia|burg" not in f and f["Mia|meer"]["sure"]
    # Fotos: am Ziel, zu Hause, zu alt, ohne Datum, doppelt
    from datetime import datetime, timezone
    at = lambda sec: datetime.fromtimestamp(now - 86400 + sec, e.tz).strftime("%Y-%m-%dT%H:%M:%S")
    e.db.run("INSERT INTO photos(owner,file,src) VALUES('frei','x.jpg','alt')")
    p = e.plan([{"local": at(20000)}, {"local": at(600)}, {"local": "2020-01-01T10:00:00"}, {}, {"src": "alt"}, {"local": at(5400)}, {"local": at(20000), "lon": 13.0, "lat": 51.0}, {"local": "kaputt"}], "person.a")
    assert p[0]["owner"].startswith("place:") and p[0]["label"] == "Schloss Ziel, Ziel"
    assert [x.get("why") for x in p[1:5]] == ["zuhause", "vorher", "ohne_datum", "doppelt"]
    assert p[5]["owner"] == "frei" and 11.3 < p[5]["lon"] < 11.7
    assert p[6]["owner"] == "frei" and p[6]["lon"] == 13.0 and p[7]["why"] == "ohne_datum"

def test_present_and_age():
    from app.extras import present, age, tags, badge
    assert present(["a", "b"], ["a", "b"], None) is True and present(["a"], ["a", "b"], None) is None and present(["a"], ["a", "b"], 1) is True and present(["a", "b"], ["a", "b"], 0) is False
    assert age("2026-05-12", date(2027, 1, 12)) == "8 Monaten" and age("2024-10-10", date(2026, 1, 10)) == "1 Jahr und 3 Monaten" and age("2026-05-12", date(2026, 5, 13)) == "1 Tag" and age("2027-05-12", date(2027, 1, 1)) is None
    assert "burg" in tags("Plassenburg") and "burg" not in tags("Burgdorf") and "wasser" in tags("Chiemsee") and "tiere" in tags("Zoo Hof")
    assert badge("x", "", "", (1, 5, 10), 7)["level"] == 2

def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    c = sqlite3.connect(tmp_path / "alt.db"); c.execute("CREATE TABLE photos(id INTEGER PRIMARY KEY, owner TEXT, file TEXT, created REAL)"); c.execute("INSERT INTO photos VALUES(1,'frei','a.jpg',1)"); c.commit(); c.close()
    s = Store(tmp_path / "alt.db"); s = Store(tmp_path / "alt.db")
    assert s.one("SELECT ts, star, file FROM photos") == {"ts": None, "star": 0, "file": "a.jpg"}
