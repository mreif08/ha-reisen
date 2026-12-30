import asyncio, sys, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from datetime import date, datetime, timedelta
from test_engine import engine
from app.studio import Studio, QUIET

def setup(tmp_path, days):
    now = time.time()
    e = engine(tmp_path, (date.today() - timedelta(days=days)).isoformat(), now)
    e.db.put("live", e.start)
    s = e.studio = Studio(e.db, e, tmp_path, {"film_abfrage": False})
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
    s = e.studio = Studio(e.db, e, tmp_path, {"film_abfrage": False})
    assert s.due(now) == []
    asyncio.run(e.ingest())
    assert s.due(now) == ["vorschau"]

def test_asks_before_filming(tmp_path):
    now = time.time()
    e = engine(tmp_path, (date.today() + timedelta(days=3)).isoformat(), now)
    s = e.studio = Studio(e.db, e, tmp_path, {"film_abfrage": True, "benachrichtigen": ["notify.x"]})
    asyncio.run(e.ingest())
    assert s.due(now) == [] and s.questions(now) == ["vorschau"]
    c = s.check("vorschau")
    assert c["photos"] == 0 and c["days"] and all(d["n"] == 0 for d in c["days"]) and not c["exists"]
    s.answer("vorschau", "spaeter")
    assert s.questions(now) == [] and s.questions(now + 4 * 86400)[:1] in ([], ["vorschau"])
    s.answer("vorschau", "nein"); assert s.questions(now + 30 * 86400) == [] and s.due(now) == []
    s.answer("vorschau", "ja"); assert s.queue == ["vorschau"] and s.due(now) == ["vorschau"] and s.questions(now) == []
    # Film ist da: keine Frage mehr, nach neuem Foto und Ruhezeit wieder eine
    s.queue.clear(); e.db.run("DELETE FROM filmwunsch")
    e.db.run("INSERT INTO films(file,name,year,size,created,key,sig,hidden) VALUES('a.mp4','n',2026,1,1,'vorschau',?,0)", s.signature(e.period("vorschau")))
    assert s.questions(now) == []
    e.db.run("INSERT INTO photos(owner,file,ts) VALUES('frei','f.jpg',?)", now - 40000)
    assert s.questions(now) == [] and s.questions(now + QUIET + 5) == ["vorschau"]
    assert s.check("vorschau")["photos"] == 1 and s.check("vorschau")["exists"]

def test_push_once_per_question(tmp_path, monkeypatch):
    e, s, now = setup(tmp_path, 100)
    s.o = {"benachrichtigen": ["notify.handy"]}
    monkeypatch.setattr(s, "questions", lambda now=None: ["reise:5000"])
    monkeypatch.setattr(s, "check", lambda k: {"label": "Ort", "photos": 2, "days": [{"n": 0}, {"n": 2}]})
    import app.studio as m
    class Noon(datetime):
        @classmethod
        def fromtimestamp(cls, t, tz=None): return datetime(2027, 3, 1, 12, tzinfo=tz)
    monkeypatch.setattr(m, "datetime", Noon)
    sent = []
    async def act(d, n, data): sent.append((d, n, data["message"]))
    e.act = act
    asyncio.run(s.push()); asyncio.run(s.push())
    assert sent == [("notify", "handy", "2 Fotos dabei, an 1 Tag fehlen noch welche.")]

def test_jellyfin_export(tmp_path, monkeypatch):
    now = time.time()
    e = engine(tmp_path, (date.today() + timedelta(days=3)).isoformat(), now)
    share, films = tmp_path / "share", tmp_path / "filme"; share.mkdir(); films.mkdir()
    s = Studio(e.db, e, films, {"jellyfin_ordner": str(share), "film_format": "beide"})
    monkeypatch.delenv("DEV", raising=False)
    asyncio.run(e.ingest())
    (films / "a.mp4").write_bytes(b"hoch" * 100)
    e.db.run("INSERT INTO films(file,name,year,size,created,key,sig,hidden,label,start,secs,fmt) VALUES('a.mp4','Reise Köln & Bonn 2027-01-02.mp4',2027,1,1,'vorschau','x',0,'Köln & Bonn',?,9,'hoch')", now)
    # ohne eingebundene Freigabe wird nichts geschrieben
    assert s.target() is None and s.export() is False and list(share.iterdir()) == [] and s.jellyfin()["ok"] is False
    monkeypatch.setattr("os.path.ismount", lambda p: str(p) == str(share))
    assert s.missing() == ["vorschau"]
    assert s.export() is True and s.export() is False
    v = [f.name for f in (share / "reisen-hochkant").iterdir()]
    assert "Reise Köln Bonn 2027-01-02.mp4" in [n.replace("   ", " ") for n in v] and any(n.endswith(".nfo") for n in v) and not (share / "reisen-quer").exists()
    assert "Köln &amp; Bonn" in next((share / "reisen-hochkant").glob("*.nfo")).read_text()
    (films / "b.mp4").write_bytes(b"quer" * 100); e.db.run("UPDATE films SET alt='b.mp4'")
    assert s.missing() == [] and s.export() is True and len(list((share / "reisen-quer").glob("*.mp4"))) == 1
    # fremde Dateien bleiben unberührt, eigene verschwinden beim Löschen
    (share / "reisen-quer" / "Omas Geburtstag.mp4").write_bytes(b"x")
    s.remove(e.db.one("SELECT * FROM films")); s.export()
    assert [f.name for f in (share / "reisen-quer").iterdir()] == ["Omas Geburtstag.mp4"] and list((share / "reisen-hochkant").iterdir()) == [] and not (films / "b.mp4").exists()
