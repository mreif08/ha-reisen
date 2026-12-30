import sys, pathlib
sys.path[:0] = [str(pathlib.Path(__file__).parent), str(pathlib.Path(__file__).parents[1] / "reisen")]
import asyncio, time
from datetime import date, timedelta
from app.texte import *
from test_engine import engine
from app.studio import Studio

KIDS = [{"name": "Mia", "geburtstag": "2024-05-03"}, {"name": "Tom", "geburtstag": "2026-02-01"}]
UR = {"id": 1, "kind": "person", "name": "Uroma Erna", "rel": "Urgroßmutter", "text": None}
def ctx(i, **k):
    return {"id": i, "group": "g", "town": "Musterstadt", "place": "Halt", "kind": "ort", "about": "", "notes": [], "born": KIDS, "kids": ["Mia", "Tom"], "day": date(2027, 3, 9), "hour": 12, **k}

def test_visit_texts_do_not_repeat():
    t = assign([ctx(i, notes=[UR], visit_no=3) for i in range(6)])
    assert list(t.values()) == ["Zu Besuch bei Uroma Erna in Musterstadt", "Mia und Tom bei der Urgroßmutter", "Schon der 3. Besuch in diesem Jahr", "Zeit mit Uroma Erna"]
    assert assign([ctx(1, notes=[{**UR, "name": None}])])[1] == "Zu Besuch bei der Urgroßmutter in Musterstadt"

def test_only_known_facts():
    assert "Mia" not in str(assign([ctx(i, notes=[UR], kids=[]) for i in range(5)]))
    assert assign([ctx(1, notes=[UR], kind="sehenswert", place="Burg X", about="Die Burg X (auch Y) ist eine Höhenburg bei Musterstadt.")])[1] == "Eine Höhenburg bei Musterstadt"
    assert assign([ctx(1)]) == {}

def test_calendar():
    assert easter(2027) == date(2027, 3, 28) and easter(2026) == date(2026, 4, 5)
    assert assign([ctx(1, day=date(2027, 5, 3))])[1] == "Mia wird 3!" and 1 not in assign([ctx(1, day=date(2027, 5, 3), kids=["Tom"])])
    assert assign([ctx(1, day=date(2027, 1, 1))])[1] == "Neujahr in Musterstadt"
    assert assign([ctx(1, notes=[{"id": 4, "kind": "anlass", "text": "Uromas 90. Geburtstag", "name": None}], day=date(2027, 1, 1))])[1] == "Uromas 90. Geburtstag"

def test_engine_caption_and_override(tmp_path):
    now = time.time()
    e = engine(tmp_path, (date.today() + timedelta(days=3)).isoformat(), now)
    e.o["kinder"] = KIDS
    s = e.studio = Studio(e.db, e, tmp_path, {})
    asyncio.run(e.ingest())
    t = e.db.run("INSERT INTO towns(key,name,state,country,lon,lat) VALUES('x','Ziel','DE-NI','DE',12,50)").lastrowid
    e.db.run("UPDATE places SET town=?, done=1, name='Hauptstraße'", t); e.rev += 1
    pid = e.db.one("SELECT id FROM places")["id"]
    for k in range(2):
        e.db.run("INSERT INTO photos(owner,file,ts) VALUES(?,?,?)", f"place:{pid}", f"{k}.jpg", now - 60000 + k * 500)
    e.db.run("INSERT INTO photos(owner,file,ts) VALUES('frei','u.jpg',?)", now - 86400 + 5400)
    sig = s.signature(e.period("vorschau"))
    b = e.build(e.first.year, "alle")
    assert b["hosts"] and b["hosts"][0]["town"] == f"town:{t}"
    e.db.run("INSERT INTO notes(place,kind,name,rel) VALUES(?,'person','Uroma Erna','Urgroßmutter')", f"town:{t}"); e.rev += 1
    assert s.signature(e.period("vorschau")) != sig
    b = e.build(e.first.year, "alle")
    txt = [f["text"] for f in sorted(b["photos"], key=lambda f: f["ts"])]
    assert b["hosts"] == [] and "Zu Besuch bei Uroma Erna in Ziel" in txt and b["trips"][0]["why"] == "Zu Besuch bei Uroma Erna"
    assert all("text" in f for f in b["trips"][0]["photos"])
    k = b["photos"][0]["id"]
    e.db.run("UPDATE photos SET caption='' WHERE id=?", k)
    assert next(f for f in e.build(e.first.year, "alle")["photos"] if f["id"] == k)["text"] is None
