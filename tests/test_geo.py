import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "reisen"))
from app.geo import *

HOME = (11.0, 50.0)

def still(lon, lat, t0, t1, step=300):
    return [(lon, lat, t, 10) for t in range(t0, t1 + 1, step)]

def drive(a, b, t0, t1, step=60):
    return [(a[0] + (b[0]-a[0])*(t-t0)/(t1-t0), a[1] + (b[1]-a[1])*(t-t0)/(t1-t0), t, 10) for t in range(t0, t1 + 1, step)]

DAY = still(*HOME, 0, 3600) + drive(HOME, (12.0, 50.0), 3660, 7260) + still(12.0, 50.0, 7320, 100000) + drive((12.0, 50.0), HOME, 100060, 103660) + still(*HOME, 103720, 110000)

def test_clean_spike_and_accuracy():
    p = still(*HOME, 0, 1200)
    p.insert(2, (13.0, 51.0, 450, 10)); p.append((11.5, 50, 1300, 900))
    assert all(dist(q, HOME) < .1 for q in clean(p))

def test_segment_roundtrip():
    st, mv = segment(clean(DAY), 110000)
    assert len(st) == 3 and len(mv) == 2
    assert abs(mv[0]["km"] - dist(HOME, (12, 50))) < 1

def test_silent_phone_counts_as_stay():
    p = still(*HOME, 0, 300) + [(11.1, 50.0, 20000, 10)] + still(11.1, 50.0, 20060, 22000)
    st, _ = segment(p, 22000)
    assert len(st) == 2 and st[0]["end"] > 19000

def test_empty_and_single():
    assert segment([], 0) == ([], [])
    st, mv = segment([(11, 50, 0, 5)], 100)
    assert mv == []

def test_trip_and_errand():
    st, mv = segment(clean(DAY), 110000)
    for s in st: s["home"] = dist(HOME, (s["lon"], s["lat"])) < .2
    t = trips(st, mv, HOME, 50, lambda a, b: 1)
    assert len(t) == 1 and t[0]["open"] is False and 70 < t[0]["far"] < 73
    assert trips(st, mv, HOME, 100, lambda a, b: 0) == []

def test_shared_and_borrow():
    a, b = segment(clean(DAY), 110000), segment(clean(DAY[::12] + [DAY[-1]]), 110000)
    m = b[1][0]
    assert shared_with(m, *a) and len(borrow(m, a[1])) > len(m["path"])
    other = segment(clean([(x, y + 1, t, c) for x, y, t, c in DAY]), 110000)
    assert not shared_with(m, *other)

def test_modes():
    assert mode_of(drive(HOME, (11.01, 50), 0, 900)) == "fuss"
    assert mode_of(drive(HOME, (12, 50), 0, 2400)) == "auto"
    assert mode_of(drive(HOME, (15, 50), 0, 2400)) == "flug"
    assert mode_of(drive(HOME, (12, 50), 0, 1500), airfield=True) == "flug"
