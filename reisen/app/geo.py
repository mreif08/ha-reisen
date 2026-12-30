"""Reine Rechenlogik: Punkte -> Aufenthalte und Fahrten -> Reisen. Ohne Netz und Datenbank."""
from bisect import bisect_right
from math import asin, cos, radians, sin, sqrt

STAY_RADIUS = 0.15      # km
STAY_MIN = 10 * 60      # s
MAX_ACC = 200           # m


def dist(a, b):
    """km zwischen (lon, lat, ...) und (lon, lat, ...)"""
    p1, p2 = radians(a[1]), radians(b[1])
    x = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(b[0] - a[0]) / 2) ** 2
    return 12742 * asin(sqrt(min(1, x)))


def clean(points):
    """Punkte (lon, lat, ts, acc) sortieren, ungenaue und unmögliche Sprünge entfernen."""
    pts = []
    for p in sorted(points, key=lambda p: p[2]):
        if (p[3] or 0) > MAX_ACC:
            continue
        if pts and p[2] <= pts[-1][2]:
            continue
        pts.append(p)
    out = []
    for i, p in enumerate(pts):
        if 0 < i < len(pts) - 1:
            a, b = out[-1], pts[i + 1]
            d1, d2, d = dist(a, p), dist(p, b), dist(a, b)
            v = d1 / max((p[2] - a[2]) / 3600, 1e-6)
            if d1 > 0.5 and d1 + d2 > 4 * d + 0.5 and v > 200:   # Ausreißer: hin und sofort zurück
                continue
            if v > 1200:
                continue
        out.append(p)
    return out


def position(points, times, t, max_gap=900):
    """Position zur Zeit t, None wenn keine brauchbaren Nachbarpunkte da sind."""
    i = bisect_right(times, t)
    if i == 0 or i == len(times):
        return None
    a, b = points[i - 1], points[i]
    if b[2] - a[2] > max_gap and dist(a, b) > 1:
        return None
    f = (t - a[2]) / max(b[2] - a[2], 1)
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)


def simplify(path, tol=0.012):
    """Douglas-Peucker in km, iterativ."""
    if len(path) < 3:
        return path
    cuts = [0]              # alle 5 Minuten ein Punkt bleibt, damit Zeiten auf geraden Strecken stimmen
    for i, p in enumerate(path):
        if p[2] - path[cuts[-1]][2] >= 300:
            cuts.append(i)
    if cuts[-1] != len(path) - 1:
        cuts.append(len(path) - 1)
    keep, stack = set(cuts), list(zip(cuts, cuts[1:]))
    k = cos(radians(path[0][1])) * 111.32
    while stack:
        a, b = stack.pop()
        ax, ay = path[a][0] * k, path[a][1] * 110.57
        bx, by = path[b][0] * k - ax, path[b][1] * 110.57 - ay
        n = bx * bx + by * by
        best, idx = 0, None
        for i in range(a + 1, b):
            px, py = path[i][0] * k - ax, path[i][1] * 110.57 - ay
            f = max(0, min(1, (px * bx + py * by) / n)) if n else 0
            d = (px - f * bx) ** 2 + (py - f * by) ** 2
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol * tol:
            keep.add(idx)
            stack += [(a, idx), (idx, b)]
    return [path[i] for i in sorted(keep)]


def length(path):
    return sum(dist(a, b) for a, b in zip(path, path[1:]))


def mode_of(path, airfield=False):
    """fuss, rad, auto oder flug, aus dem Tempo geschätzt."""
    hops = []
    for a, b in zip(path, path[1:]):
        dt = b[2] - a[2]
        if dt >= 15:
            hops.append((dist(a, b) / (dt / 3600), dt))
    if not hops:
        return "auto"
    hops.sort()
    total, acc, p80 = sum(h[1] for h in hops), 0, hops[-1][0]
    for v, dt in hops:
        acc += dt
        if acc >= total * 0.8:
            p80 = v
            break
    if p80 > 230 or (airfield and p80 > 115):
        return "flug"
    if p80 < 7:
        return "fuss"
    if p80 < 24 and hops[-1][0] < 45:
        return "rad"
    return "auto"


def segment(points, now):
    """Bereinigte Punkte in Aufenthalte und Fahrten teilen.

    Aufenthalt: {start, end, lon, lat}; Fahrt: {start, end, path, km}.
    """
    if not points:
        return [], []
    groups = []       # [start, end, [punkte], sum_lon, sum_lat]
    for p in points:
        g = groups[-1] if groups else None
        if g:
            c = (g[3] / len(g[2]), g[4] / len(g[2]))
            r = max(STAY_RADIUS, min((p[3] or 0) / 1000, 0.2))
            if dist(c, p) <= r:
                g[1] = p[2]; g[2].append(p); g[3] += p[0]; g[4] += p[1]
                continue
            # Handys melden im Stand oft nichts: Lücke dem letzten Ort zurechnen, abzüglich Fahrzeit
            last = g[2][-1]
            idle = p[2] - last[2] - dist(last, p) / 60 * 3600
            if idle > 1500:
                g[1] = last[2] + idle
        groups.append([p[2], p[2], [p], p[0], p[1]])
    groups[-1][1] = max(groups[-1][1], now if now - groups[-1][1] < 86400 * 3 else groups[-1][1])

    stays = []
    for i, g in enumerate(groups):
        if g[1] - g[0] >= STAY_MIN:
            c = (g[3] / len(g[2]), g[4] / len(g[2]))
            s = stays[-1] if stays else None
            if s and dist((s["lon"], s["lat"]), c) < 0.2 and g[0] - s["end"] < 900:
                s["end"], s["to"] = g[1], i     # kurzer GPS-Ausreißer am selben Ort
            else:
                stays.append({"start": g[0], "end": g[1], "lon": c[0], "lat": c[1], "from": i, "to": i})
    moves = []

    def add(i0, i1, first, last):
        path = [first] if first else []
        for g in groups[i0:i1]:
            path += [(q[0], q[1], q[2]) for q in g[2]]
        if last:
            path.append(last)
        slim = path[:1]
        for q in path[1:]:
            if dist(slim[-1], q) > 0.05 or q is path[-1]:
                slim.append(q)
        km = length(slim)
        if km >= 0.3 and len(slim) > 1:
            moves.append({"start": slim[0][2], "end": slim[-1][2], "path": slim, "km": km})

    prev = None
    for s in stays:
        add(prev["to"] + 1 if prev else 0, s["from"],
            (prev["lon"], prev["lat"], prev["end"]) if prev else None, (s["lon"], s["lat"], s["start"]))
        prev = s
    if prev:
        add(prev["to"] + 1, len(groups), (prev["lon"], prev["lat"], prev["end"]), None)
    else:
        add(0, len(groups), None, None)
    for s in stays:
        del s["from"], s["to"]
    return stays, moves


def track_position(stays, moves, t):
    for s in stays:
        if s["start"] <= t <= s["end"]:
            return (s["lon"], s["lat"])
    for m in moves:
        if m["start"] <= t <= m["end"]:
            return position(m["path"], [p[2] for p in m["path"]], t, 7200)
    return None


def shared_with(move, stays, moves):
    """True, wenn die andere Person diese Fahrt mitgemacht hat."""
    o = [m for m in moves if m["end"] >= move["start"] - 600 and m["start"] <= move["end"] + 600]
    if not o:
        return False
    s = [x for x in stays if x["end"] >= move["start"] - 900 and x["start"] <= move["end"] + 900]
    times = move["path"]
    # Handys melden Positionen teils Minuten verspätet, deshalb auf langen Strecken großzügiger
    tol = min(max(2.5, move["km"] * 0.08), 15)
    # nur echte Messpunkte vergleichen: zwischen weit entfernten Punkten wäre die Luftlinie falsch
    pts = move["path"][::max(1, len(times) // 25)]
    hits = [dist(p, q) < tol for p in pts if (q := track_position(s, o, p[2]))]
    if len(hits) < 2 or sum(hits) / len(hits) < 0.7:
        return False
    ends = [q for m in o for q in (m["path"][0], m["path"][-1])] + [(x["lon"], x["lat"]) for x in s]
    return all(min(dist(e, q) for q in ends) < 3 for e in (move["path"][0], move["path"][-1]))


def borrow(move, moves):
    """Dichterer Verlauf der anderen Person für eine gemeinsame Fahrt, None wenn der eigene besser ist."""
    path = [p for m in moves for p in m["path"] if move["start"] - 600 <= p[2] <= move["end"] + 600]
    if len(path) < 1.4 * len(move["path"]):
        return None
    path.sort(key=lambda p: p[2])
    if dist(path[0], move["path"][0]) > 3 or dist(path[-1], move["path"][-1]) > 3:
        return None
    return path


def trips(stays, moves, home, min_km, night):
    """Zeiträume außer Haus. night(a, b) liefert die Zahl der Nächte dazwischen."""
    ev = sorted([(s["start"], 0, s) for s in stays] + [(m["start"], 1, m) for m in moves], key=lambda e: e[:2])
    out, cur = [], None

    def close(end=None):
        nonlocal cur
        if cur:
            t = cur
            t["end"] = end or max(x["end"] for x in t["stays"] + t["moves"])
            t["nights"] = night(t["start"], t["end"])
            t["far"] = max([dist(home, (s["lon"], s["lat"])) for s in t["stays"]]
                           + [dist(home, p) for m in t["moves"] for p in m["path"]] + [0])
            if t["far"] >= min_km or (t["nights"] and t["far"] > 3):
                out.append(t)
        cur = None

    for _, kind, e in ev:
        if kind == 0 and e.get("home"):
            open_ = cur
            close()
            if open_:
                open_["open"] = False
            continue
        if cur is None:
            cur = {"start": e["start"], "stays": [], "moves": [], "open": True}
        cur["moves" if kind else "stays"].append(e)
    close()
    return out
