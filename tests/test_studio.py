import asyncio, sys, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from datetime import date, datetime, timedelta
from test_engine import engine
from app.studio import Studio, QUIET

def setup(tmp_path, days):
    now = time.time()
    e = engine(tmp_path, (date.today() - timedelta(days=days)).isoformat(), now)
    e.db.put("live", e.start)
    s = e.studio = Studio(e.db, e, tmp_path, {})
    return e, s, now

def test_trips_months_and_photo_changes(tmp_path):
    e, s, now = setup(tmp_path, 100)
    base = datetime.combine(date.today() - timedelta(days=60), datetime.min.time(), e.tz).timestamp() + 8 * 3600
    H, Z = (11.0, 50.0), (12.0, 50.0)
    st = lambda a, b, p, h, pl: e.db.run("INSERT INTO stays VALUES('person.a',?,?,?,?,?,?)", a, b, *p, h, pl)
    mv = lambda a, b, p, q: e.db.run("INSERT INTO moves(person,start,end,km,mode,path) VALUES('person.a',?,?,71,'auto',?)", a, b, f"[[{p[0]},{p[1]},{a}],[{q[0]},{q[1]},{b}]]")
    pl = e.db.run("INSERT INTO places(lon,lat,kind,name,done) VALUES(12,50,'ort','X',1)").lastrowid
    st(base - 9e4, base, H, 1, None); mv(base, base + 3600, H, Z); st(base + 3600, base + 9e4, Z, 0, pl); mv(base + 9e4, base + 93600, Z, H); st(base + 93600, now, H, 1, None)
    keys = [p["key"] for p in e.periods(now)]
    assert sum(k.startswith("reise:") for k in keys) == 1 and any(k.startswith("monat:") for k in keys) and any(k.startswith("jahr:") for k in keys)
    due = s.due(now)
    trip = next(k for k in due if k.startswith("reise:"))
    assert any(k.startswith("monat:") for k in due)
    this_month = f"monat:{date.today():%Y-%m}"
    assert this_month not in due
    # frisch zurück: noch kein Film
    p = e.period(trip)
    assert trip not in s.due(p["b"] + 3600) and trip in s.due(p["b"] + 21 * 3600)
    # erledigt -> nicht mehr fällig; neues Foto -> erst nach der Ruhezeit
    e.db.run("INSERT INTO films(file,name,year,size,created,key,sig,hidden) VALUES('a.mp4','n',2026,1,1,?,?,0)", trip, s.signature(p))
    assert trip not in s.due(now)
    e.db.run("INSERT INTO photos(owner,file,ts) VALUES('frei','f.jpg',?)", p["a"] + 5000)
    assert trip not in s.due(now) and trip not in s.due(now + QUIET / 2) and trip in s.due(now + QUIET + 1)
    # vom Nutzer gelöscht -> kommt nicht von selbst wieder
    s.remove(e.db.one("SELECT * FROM films"))
    assert trip not in s.due(now + 9 * QUIET)
    f = e.build(date.today().year, "alle", p)
    assert f["period"]["kind"] == "reise" and f["trips"] and isinstance(f["fresh"]["badges"], list)

def test_preview_has_one_film(tmp_path):
    now = time.time()
    e = engine(tmp_path, (date.today() + timedelta(days=3)).isoformat(), now)
    s = e.studio = Studio(e.db, e, tmp_path, {})
    assert s.due(now) == []
    asyncio.run(e.ingest())
    assert s.due(now) == ["vorschau"]
