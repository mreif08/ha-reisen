"""Reine Logik für Abzeichen, erste Male, Kinder und Wetter. Ohne Netz und Datenbank."""
import re
from datetime import date

TAGS = {
    "burg": r"burg\b|schloss|schlösser|festung|ruine|residenz",
    "museum": r"museum|galerie|ausstellung|planetarium",
    "tiere": r"\bzoo|tierpark|wildpark|tiergarten|aquarium|tiergehege|vogelpark|greifvogel",
    "berg": r"\bberg\b|gipfel|aussichtspunkt|aussichtsturm|klamm|schlucht|wasserfall|höhle",
    "wasser": r"\bsee\b|badesee|stausee|talsperre|therme|freibad|hallenbad|erlebnisbad|schwimmbad|strand|seebrücke",
    "kirche": r"kirche|kapelle|\bdom\b|münster|kathedrale|basilika|kloster|abtei",
    "park": r"freizeitpark|vergnügungspark|märchenwald|kletterwald|sommerrodelbahn",
    "bahn": r"museumsbahn|schwebebahn|seilbahn|zahnradbahn|dampfbahn",
}
TAGS = {k: re.compile(v, re.I) for k, v in TAGS.items()}
# "Plassenburg" ja, "Burgdorf" nein; Eigennamen, die mit -see enden, zählen als See
LAKE = re.compile(r"\w+see\b|\bmeer\b", re.I)
SEA = re.compile(r"seebad|ostsee|nordsee|mittelmeer|adria|atlantikküste|nordfriesisch|ostfriesische insel", re.I)


def tags(name, text=""):
    # Der erste Satz aus Wikipedia sagt, was es ist; weiter hinten stehen oft andere Dinge
    head = re.split(r"(?<=[a-zäöüß)])\.\s", text or "")[0][:220]
    m = re.search(r"\b(?:ist|war|sind)\s+(.{0,110})", head)
    what = f"{name or ''} {m.group(1) if m else ''}"
    out = {k for k, r in TAGS.items() if r.search(what)}
    if LAKE.search(name or ""):
        out.add("wasser")
    return out


def by_sea(text):
    return bool(SEA.search(text or ""))


def age(born, day):
    """Alter in Worten: '7 Monaten', '1 Jahr und 3 Monaten' (nach 'mit')."""
    b, d = date.fromisoformat(born), day
    m = (d.year - b.year) * 12 + d.month - b.month - (d.day < b.day)
    if m < 0:
        return None
    if m < 1:
        n = (d - b).days
        return f"{n} Tag" + ("" if n == 1 else "en")
    y, r = divmod(m, 12)
    if y >= 4:
        return f"{y} Jahren"
    months = f"{r} Monat" + ("" if r == 1 else "en")
    years = f"{y} Jahr" + ("" if y == 1 else "en")
    return months if not y else years if not r else f"{years} und {months}"


def present(who, everyone, override):
    """True/False, None = nachfragen. Beide Eltern zusammen heißt: Kinder dabei."""
    if override is not None:
        return bool(override)
    return True if len(everyone) > 1 and set(who) >= set(everyone) else None


BADGES = [  # Schlüssel, Titel, Einheit, Stufen Bronze/Silber/Gold
    ("km", "Kilometerfresser", "km", (1000, 5000, 15000)),
    ("orte", "Ortskundig", "Orte", (10, 25, 60)),
    ("naechte", "Kofferkinder", "Nächte", (5, 15, 40)),
    ("laender", "Grenzgänger", "Länder", (2, 4, 8)),
    ("bundesland", "Rubbelkönige", "Bundesländer", (3, 8, 16)),
    ("burg", "Burgherren", "Burgen und Schlösser", (1, 5, 10)),
    ("museum", "Museumsfüchse", "Museen", (1, 5, 10)),
    ("tiere", "Tierfreunde", "Zoos und Tierparks", (1, 3, 8)),
    ("berg", "Gipfelstürmer", "Berge und Aussichten", (1, 5, 10)),
    ("wasser", "Wasserratten", "Seen, Bäder und Strände", (1, 5, 10)),
    ("kirche", "Turmschauer", "Kirchen und Klöster", (1, 5, 10)),
    ("park", "Achterbahner", "Freizeitparks", (1, 3, 6)),
    ("flug", "Luftikusse", "Flüge", (1, 5, 20)),
    ("sonne", "Sonnenkinder", "Reisetage ab 25 Grad", (3, 10, 25)),
    ("regen", "Regentrotzer", "nasse Reisetage", (3, 10, 25)),
    ("frost", "Frostbeulen", "Reisetage mit Dauerfrost", (1, 5, 15)),
    ("fotos", "Knipser", "Fotos", (25, 250, 1000)),
]


def badge(key, title, unit, steps, n):
    level = sum(n >= s for s in steps)
    return {"key": key, "title": title, "unit": unit, "n": round(n), "level": level, "next": steps[level] if level < len(steps) else None}


def badges(counts):
    out = [badge(k, t, u, s, counts.get(k, 0)) for k, t, u, s in BADGES]
    return sorted(out, key=lambda b: (-b["level"], -(b["n"] / b["next"] if b["next"] else 1)))


def day_kind(w):
    """Zähler, zu denen ein Reisetag beiträgt."""
    if not w or w.get("max") is None:
        return set()
    return {k for k, ok in (("sonne", w["max"] >= 25), ("regen", (w.get("rain") or 0) >= 3), ("frost", w["max"] < 0)) if ok}
