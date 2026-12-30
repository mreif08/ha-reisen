"""Ortsnamen (OpenStreetMap/Nominatim) und Bilder (Wikipedia, Wikidata, Wikimedia Commons)."""
import asyncio
import hashlib
import html
import logging
import re
import time

from .geo import dist

LOG = logging.getLogger("reisen.lookup")
UA = {"User-Agent": "ha-reisen/1.0 (+https://github.com/mreif08/ha-reisen)"}
WIKI = "https://de.wikipedia.org/w/api.php"
DATA = "https://www.wikidata.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"

SIGHT = re.compile(
    r"burg|schloss|schlösser|festung|ruine|museum|zoo|tierpark|wildpark|freizeitpark|tropfsteinhöhle|höhle|talsperre|stausee|"
    r"\bsee\b|badesee|aussichtsturm|aussichtspunkt|\bturm\b|\bberg\b|gipfel|wasserfall|dom\b|kathedrale|basilika|kloster|abtei|"
    r"botanischer garten|\bpark\b|nationalpark|naturpark|leuchtturm|seebrücke|\bstrand|insel|therme|freilichtbühne|theater|oper\b|"
    r"altstadt|marktplatz|denkmal|sehenswürdigkeit|stadion|schwebebahn|seilbahn|museumsbahn|planetarium|aquarium|windmühle|klamm|schlucht|"
    r"kirche|kapelle", re.I)
MINOR = re.compile(r"kirche|kapelle|denkmal|\bberg\b|\bturm\b|stadion", re.I)
NOPE = re.compile(r"ortsteil|gemeinde|stadtteil|straße|bahnhof|haltepunkt|unternehmen|schule|gymnasium|wüstung|siedlung|adelsgeschlecht|"
                  r"wahlkreis|person|verein|friedhof|krankenhaus|naturschutzgebiet|kreisstraße|stolperstein|autobahn|fluss|\bbach\b", re.I)
BADIMG = re.compile(r"\.svg$|\.gif$|\.tiff?$|\.pdf$|wappen|coat|\bcoa\b|karte|\bmap\b|locator|flagge|flag_|logo|lageplan", re.I)


def rate_sights(pages, lon, lat):
    """Wikipedia-Treffer nach Eignung sortieren: [{title, km, major, ...}]"""
    out = []
    for p in pages:
        c = (p.get("coordinates") or [{}])[0]
        if "lat" not in c:
            continue
        # "Burg in der Gemeinde Kulmbach" -> nur "Burg" zählt; der Titel hilft, wenn die Beschreibung nichts sagt
        head = re.split(r"\b(?:in|im|von|bei|an|am|auf|der|des|nahe)\b", p.get("description") or "")[0]
        text = head if SIGHT.search(head) else p["title"]
        if NOPE.search(head) or not SIGHT.search(text):
            continue
        out.append({"title": p["title"], "km": round(dist((lon, lat), (c["lon"], c["lat"])), 3),
                    "major": not (MINOR.search(text) and not SIGHT.search(MINOR.sub("", text))),
                    "text": (p.get("extract") or p.get("description") or "").strip(),
                    "file": p.get("pageimage"), "item": (p.get("pageprops") or {}).get("wikibase_item")})
    return sorted(out, key=lambda x: (not x["major"], x["km"]))


class Lookup:
    def __init__(self, session, imgdir):
        self.s, self.imgdir, self.last = session, imgdir, 0

    async def get(self, url, **params):
        async with self.s.get(url, params=params, headers=UA, timeout=30) as r:
            r.raise_for_status()
            return await r.json(content_type=None)

    async def reverse(self, lon, lat, zoom):
        # Nutzungsregel von Nominatim: höchstens eine Anfrage pro Sekunde
        await asyncio.sleep(max(0, self.last + 1.2 - time.monotonic()))
        self.last = time.monotonic()
        return await self.get("https://nominatim.openstreetmap.org/reverse", lat=lat, lon=lon, zoom=zoom, format="jsonv2",
                              addressdetails=1, extratags=1, **{"accept-language": "de"})

    async def picture(self, item, file):
        """Bestes Bild laden, liefert (Dateiname, Bildnachweis, Link) oder (None, None, None)."""
        files = []
        if item:
            d = await self.get(DATA, action="wbgetclaims", entity=item, property="P18", format="json")
            for c in (d.get("claims") or {}).get("P18", []):
                v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                if v:
                    files.append(v)
        if file:
            files.append(file)
        for f in files[:4]:
            if BADIMG.search(f):
                continue
            d = await self.get(COMMONS, action="query", titles="File:" + f, prop="imageinfo", iiprop="url|extmetadata",
                               iiurlwidth=1280, format="json", formatversion=2)
            info = (d["query"]["pages"][0].get("imageinfo") or [None])[0]
            if not info:
                continue
            m = info.get("extmetadata", {})
            who = html.unescape(re.sub(r"<[^>]+>", "", m.get("Artist", {}).get("value", ""))).strip()
            who = re.sub(r"\s+", " ", who)[:80] or "unbekannt"
            lic = m.get("LicenseShortName", {}).get("value", "siehe Quelle")
            async with self.s.get(info.get("thumburl") or info["url"], headers=UA, timeout=60) as r:
                r.raise_for_status()
                if not r.content_type.startswith("image/"):
                    continue
                body = await r.content.read(8_000_001)
                while len(body) <= 8_000_000 and (more := await r.content.read(1 << 20)):
                    body += more
            if len(body) > 8_000_000:
                continue
            ext = {"image/png": "png", "image/webp": "webp"}.get(r.content_type, "jpg")
            name = f"w{hashlib.sha1(f.encode()).hexdigest()[:16]}.{ext}"
            (self.imgdir / name).write_bytes(body)
            return name, f"{who}, {lic}, Wikimedia Commons", info.get("descriptionurl")
        return None, None, None

    async def town(self, lon, lat):
        d = await self.reverse(round(lon, 3), round(lat, 3), 10)
        a = d.get("address")
        if not a:
            return None
        name = next((a[k] for k in ("city", "town", "village", "municipality", "hamlet", "county") if a.get(k)), d.get("name") or "Unbekannt")
        x = d.get("extratags") or {}
        t = {"key": f'{d.get("osm_type")}{d.get("osm_id")}', "name": name, "state": a.get("ISO3166-2-lvl4"), "state_name": a.get("state") or name,
             "country": (a.get("country_code") or "").upper(), "country_name": a.get("country"), "county": a.get("county") or name,
             "lon": float(d.get("lon", lon)), "lat": float(d.get("lat", lat)), "item": x.get("wikidata"), "wiki": x.get("wikipedia")}
        return t

    async def town_media(self, t):
        text, file = "", None
        title = None
        if t["item"]:
            d = await self.get(DATA, action="wbgetentities", ids=t["item"], props="sitelinks", sitefilter="dewiki", format="json")
            title = d.get("entities", {}).get(t["item"], {}).get("sitelinks", {}).get("dewiki", {}).get("title")
        if not title and (t["wiki"] or "").startswith("de:"):
            title = t["wiki"][3:]
        if title:
            d = await self.get(WIKI, action="query", titles=title, prop="extracts|pageimages", piprop="name", exintro=1, explaintext=1,
                               exsentences=2, redirects=1, format="json", formatversion=2)
            p = d["query"]["pages"][0]
            text, file = p.get("extract") or "", p.get("pageimage")
        return (*await self.picture(t["item"], file), text)

    async def weather(self, lat, lon, first, last, archive=False):
        """Tageswerte von Open-Meteo: {Tag: {code, max, min, rain, snow}}"""
        url = "https://archive-api.open-meteo.com/v1/archive" if archive else "https://api.open-meteo.com/v1/forecast"
        d = (await self.get(url, latitude=lat, longitude=lon, start_date=first, end_date=last, timezone="auto",
                            daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,snowfall_sum"))["daily"]
        return {t: {"code": d["weather_code"][i], "max": d["temperature_2m_max"][i], "min": d["temperature_2m_min"][i],
                    "rain": d["precipitation_sum"][i], "snow": d["snowfall_sum"][i]} for i, t in enumerate(d["time"])}

    async def sights(self, lon, lat):
        d = await self.get(WIKI, action="query", generator="geosearch", ggscoord=f"{lat:.5f}|{lon:.5f}", ggsradius=800, ggslimit=20,
                           prop="coordinates|pageimages|description|extracts|pageprops", ppprop="wikibase_item", piprop="name", pilimit=20,
                           colimit=20, exintro=1, explaintext=1, exsentences=2, exlimit=20, format="json", formatversion=2)
        return rate_sights((d.get("query") or {}).get("pages", []), lon, lat)
