"""Bildtexte aus Notizbuch, Orten, Kalender, Wetter und Kindern. Reine Logik, kein Dienst von außen.

Grundsatz: nur behaupten, was die App weiß. Wer auf dem Bild zu sehen ist, weiß sie nicht.
"""
import re
from datetime import date, timedelta

RELATIONS = {  # Auswahl -> Dativ
    "Urgroßmutter": "der Urgroßmutter", "Urgroßvater": "dem Urgroßvater", "Urgroßeltern": "den Urgroßeltern",
    "Großmutter": "der Großmutter", "Großvater": "dem Großvater", "Großeltern": "den Großeltern",
    "Tante": "der Tante", "Onkel": "dem Onkel", "Tante und Onkel": "Tante und Onkel", "Cousin oder Cousine": "Cousin und Cousine",
    "Pate oder Patin": "den Paten", "Familie": "der Familie", "Freunde": "Freunden"}


def names(l):
    return l[0] if len(l) == 1 else ", ".join(l[:-1]) + " und " + l[-1] if l else ""


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(y, f // 31, f % 31 + 1)


def holiday(d, hour):
    e = easter(d.year)
    return {(12, 24): "Heiligabend", (12, 25): "Weihnachten", (12, 26): "Weihnachten", (1, 1): "Neujahr"}.get((d.month, d.day)) \
        or ("Silvester" if (d.month, d.day) == (12, 31) and hour >= 15 else None) \
        or {e: "Ostersonntag", e + timedelta(days=1): "Ostermontag", e + timedelta(days=49): "Pfingstsonntag"}.get(d)


def birthday(kids, d):
    out = []
    for k in kids:
        try:
            b = date.fromisoformat(k["geburtstag"])
        except (KeyError, TypeError, ValueError):
            continue
        if (b.month, b.day) == (d.month, d.day) and d.year > b.year:
            out.append((k["name"], d.year - b.year))
    return out


def host(note):
    """'Uroma Erna' oder 'der Urgroßmutter', passend nach 'bei'."""
    return note.get("name") or RELATIONS.get(note.get("rel")) or None


def essence(name, text):
    """'Die Burg X ist eine Höhenburg bei Y.' -> 'eine Höhenburg bei Y'"""
    first = re.split(r"(?<=[a-zäöüß)])\.\s", re.sub(r"\s*\([^)]*\)", "", text or ""))[0].rstrip(".")
    m = re.search(r"\b(?:ist|war|sind)\s+((?:ein|eine|einer|das|die|der)\s.+)", first)
    what = re.split(r",| und (?:wurde|ist|liegt|gehört)| sowie | mit ", m.group(1))[0].strip() if m else ""
    return what if 5 < len(what) <= 60 else ""


def candidates(p):
    """Mögliche Texte für ein Foto, der beste zuerst: [(Schlüssel, [Varianten])].

    p: town, place, kind, about, notes, kids, born, day (date), hour, weather, firsts, visit_no, arrival, last, heading, sea
    """
    town, kids = p.get("town"), names(p.get("kids") or [])
    inn = f" in {town}" if town else ""
    out = []
    for n, y in birthday(p.get("born") or [], p["day"]):
        if n in (p.get("kids") or []):
            out.append((f"geb-{n}", [f"{n} wird {y}!"]))
    for f in p.get("firsts") or []:
        out.append((f"erst-{f['title']}", [f"{f['title']}: {names(f['kids'])}"]))
    for n in p["notes"]:
        if n["kind"] == "anlass":
            out.append((f"anlass-{n['id']}", [n["text"] or n["name"]]))
    h = holiday(p["day"], p["hour"])
    if h:
        out.append((f"fest-{h}", [h + inn]))
    for n in p["notes"]:
        if n["kind"] == "person" and p.get("kind") != "sehenswert":
            who, l = host(n), []
            if n.get("text"):
                out.append((f"satz-{n['id']}", [n["text"]]))
            if who:
                out.append((f"besuch-{n['id']}", [f"Zu Besuch bei {who}{inn}"]))
                if kids and n.get("rel") in RELATIONS and n.get("rel") != "Freunde":
                    out.append((f"kinder-{n['id']}", [f"{kids} bei {RELATIONS[n['rel']]}"]))
                if (p.get("visit_no") or 0) >= 2:
                    out.append((f"wieder-{n['id']}", [f"Schon der {p['visit_no']}. Besuch in diesem Jahr"]))
                l.append(f"Zeit mit {n['name']}" if n.get("name") else f"Ein Tag bei {who}")
                out.append((f"zeit-{n['id']}", l))
        elif n["kind"] == "ort" and n.get("text"):
            out.append((f"satz-{n['id']}", [n["text"]]))
    if p.get("kind") == "sehenswert":
        what = essence(p["place"], p.get("about"))
        if what:
            out.append((f"info-{p['place']}", [f"{what[0].upper()}{what[1:]}"]))
        if kids:
            out.append((f"mit-{p['place']}", [f"Ausflug mit {kids}"]))
    if p.get("heading"):
        out.append(("hin", [f"Auf dem Weg nach {p['heading']}"]))
    if p.get("arrival") and town:
        out.append((f"an-{town}", [f"Angekommen in {town}"]))
    if p.get("last") and town:
        out.append(("ende", [f"Letzter Tag in {town}"]))
    w, h24 = p.get("weather") or {}, p["hour"]
    if (w.get("snow") or 0) > 0:
        out.append((f"schnee-{town}", [f"Schnee{inn}"]))
    elif (w.get("rain") or 0) >= 5:
        out.append((f"regen-{town}", [f"Ein Regentag{inn}"]))
    elif w.get("code") == 0 and 8 <= h24 < 18:
        out.append((f"sonne-{town}", [f"Sonne{inn}"]))
    if town and p.get("kind") != "alltag":
        part = "Früh am Morgen" if 4 <= h24 < 8 else "Abends" if 18 <= h24 < 23 else None
        if part:
            out.append((f"{part}-{town}", [f"{part}{inn}"]))
    return out


def assign(photos):
    """Texte verteilen, ohne sich in einer Reise zu wiederholen. photos: zeitlich sortierte Kontexte mit 'group'."""
    used, out = set(), {}
    for p in photos:
        for key, variants in candidates(p):
            k = (p["group"], key)
            if k not in used:
                used.add(k)
                out[p["id"]] = variants[p["id"] % len(variants)]
                break
    return out
