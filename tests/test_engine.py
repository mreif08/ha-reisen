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
