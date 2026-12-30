import asyncio
import json
import logging
import os
import re
import secrets
import time
from datetime import date, datetime
from pathlib import Path

from aiohttp import ClientSession, web

from .engine import Engine
from .lookup import Lookup
from .store import Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
DATA = Path(os.environ.get("DATA_DIR", "/data"))
STATIC = Path(__file__).parents[1] / "static"
IMG = DATA / "bilder"
FILM = DATA / "filme"
MAX_FILM = 600_000_000
OWNER = re.compile(r"^((place|town|trip):\d+|frei)$")
VISIT = re.compile(r"^(visit:\d+:\d+|trip:\d+)$")
MODES = {"fuss", "rad", "auto", "bahn", "schiff", "flug"}
KINDS = {"ort", "sehenswert", "alltag"}
R = web.RouteTableDef()


@web.middleware
async def guard(req, handler):
    # Nur der Ingress von Home Assistant darf zugreifen, er prüft die Anmeldung
    if not os.environ.get("DEV") and req.remote not in ("172.30.32.2", "127.0.0.1"):
        raise web.HTTPForbidden()
    res = await handler(req)
    if not res.prepared:
        res.headers.setdefault("Cache-Control", "no-cache")
    return res


def args(req):
    e = req.app["engine"]
    try:
        y = int(req.query.get("year") or e.day(time.time()).year)
    except ValueError:
        raise web.HTTPBadRequest()
    return max(e.first.year, min(y, 2200)), req.query.get("who", "alle")


def reply(data):
    r = web.json_response(data, dumps=lambda d: json.dumps(d, ensure_ascii=False, separators=(",", ":")))
    r.enable_compression()
    return r


@R.get("/")
async def index(req):
    return web.FileResponse(STATIC / "index.html")


@R.get("/api/state")
async def state(req):
    e = req.app["engine"]
    if not e.home:
        return web.json_response({"loading": True, "error": e.error})
    return reply(e.build(*args(req)))


@R.get("/api/tracks")
async def tracks(req):
    return reply(req.app["engine"].tracks(*args(req)))


@R.get("/api/heat")
async def heat(req):
    return reply(req.app["engine"].heat(*args(req)))


@R.get(r"/bilder/{name:[a-z0-9]+\.(jpg|png|webp)}")
async def image(req):
    f = IMG / req.match_info["name"]
    if not f.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(f, headers={"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@R.post("/api/edit")
async def edit(req):
    """{id, name?, kind?, hidden?, sight?} für Orte, {id, title?, note?} für Reisen, {id, mode} für Fahrten"""
    e, d = req.app["engine"], await req.json()
    ident = str(d.get("id", ""))
    text = lambda k: (str(d[k]).strip()[:500] or None) if d.get(k) is not None else None
    if ident.startswith("person.") and "|" in ident and d.get("mode") in MODES:
        who, start = ident.rsplit("|", 1)
        e.db.run("UPDATE moves SET mode_user=? WHERE person=? AND start=?", d["mode"], who, float(start))
    elif "kid" in d:
        if not VISIT.match(ident) or d["kid"] not in [k["name"] for k in e.kids()] or d.get("present") not in (True, False, None):
            raise web.HTTPBadRequest()
        e.set_kid(ident, d["kid"], d.get("present"))
    elif ident == "first":
        if "add" in d:
            a = d["add"]
            try:
                ts = datetime.combine(date.fromisoformat(a["day"]), datetime.min.time().replace(hour=12), e.tz).timestamp()
                child, title = a["child"], str(a["title"]).strip()[:120]
            except (KeyError, TypeError, ValueError):
                raise web.HTTPBadRequest()
            if child not in [k["name"] for k in e.kids()] or not title:
                raise web.HTTPBadRequest()
            e.db.run("INSERT INTO firsts VALUES(?,?,?,?,?,'ja')", "eigen|" + secrets.token_hex(8), child, title, ts, a.get("owner") if OWNER.match(str(a.get("owner"))) else None)
        elif d.get("status") not in ("ja", "nein") or not e.confirm_first(str(d.get("key")), d["status"]):
            raise web.HTTPNotFound()
    elif re.fullmatch(r"photo:\d+", ident):
        k = int(ident[6:])
        if d.get("owner") and OWNER.match(d["owner"]):
            e.db.run("UPDATE photos SET owner=? WHERE id=?", d["owner"], k)
        if "star" in d:
            e.db.run("UPDATE photos SET star=? WHERE id=?", int(time.time()) if d["star"] else 0, k)
    elif not OWNER.match(ident):
        raise web.HTTPBadRequest()
    elif ident.startswith("trip:"):
        k = int(ident[5:])
        e.db.run("INSERT OR IGNORE INTO trips(start) VALUES(?)", k)
        for f in ("title", "note"):
            if f in d:
                e.db.run(f"UPDATE trips SET {f}=? WHERE start=?", text(f), k)
    elif ident.startswith("place:"):
        k = int(ident[6:])
        if "sight" in d and not await e.pick_sight(k, d["sight"]):
            raise web.HTTPNotFound()
        if "name" in d:
            e.db.run("UPDATE places SET user_name=? WHERE id=?", text("name"), k)
        if d.get("kind") in KINDS:
            e.db.run("UPDATE places SET user_kind=? WHERE id=?", d["kind"], k)
        if "hidden" in d:
            e.db.run("UPDATE places SET hidden=? WHERE id=?", int(bool(d["hidden"])), k)
    e.rev += 1
    return web.json_response({"ok": True})


@R.post("/api/plan")
async def plan(req):
    """Vor dem Hochladen: Welche Fotos gehören wohin?"""
    d = await req.json()
    if not isinstance(d.get("items"), list):
        raise web.HTTPBadRequest()
    return reply(req.app["engine"].plan(d["items"], d.get("who")))


async def jpeg(req, prefix):
    body = await req.read()
    if not (body[:3] == b"\xff\xd8\xff" and len(body) > 200):
        raise web.HTTPUnsupportedMediaType()
    name = f"{prefix}{secrets.token_hex(10)}.jpg"
    (IMG / name).write_bytes(body)
    return name


@R.post("/api/photo")
async def photo(req):
    e, q = req.app["engine"], req.query
    owner = q.get("id", "")
    if not OWNER.match(owner):
        raise web.HTTPBadRequest()
    try:
        ts, lon, lat = (float(q[k]) if q.get(k) else None for k in ("ts", "lon", "lat"))
    except ValueError:
        raise web.HTTPBadRequest()
    name = await jpeg(req, "p")
    if owner.startswith("trip:"):
        e.db.run("INSERT OR IGNORE INTO trips(start) VALUES(?)", int(owner[5:]))
    k = e.db.run("INSERT INTO photos(owner,file,created,ts,lon,lat,src) VALUES(?,?,?,?,?,?,?)", owner, name, time.time(), ts, lon, lat, (q.get("src") or "")[:200] or None).lastrowid
    e.rev += 1
    return web.json_response({"ok": True, "id": k, "file": name})


@R.post(r"/api/photo/{id:\d+}/klein")
async def photo_small(req):
    e, k = req.app["engine"], int(req.match_info["id"])
    if not e.db.one("SELECT 1 x FROM photos WHERE id=? AND thumb IS NULL", k):
        raise web.HTTPNotFound()
    e.db.run("UPDATE photos SET thumb=? WHERE id=?", await jpeg(req, "k"), k)
    e.rev += 1
    return web.json_response({"ok": True})


@R.delete(r"/api/photo/{id:\d+}")
async def photo_delete(req):
    e, k = req.app["engine"], int(req.match_info["id"])
    r = e.db.one("SELECT file, thumb FROM photos WHERE id=?", k)
    if not r:
        raise web.HTTPNotFound()
    e.db.run("DELETE FROM photos WHERE id=?", k)
    for f in (r["file"], r["thumb"]):
        if f:
            (IMG / f).unlink(missing_ok=True)
    e.rev += 1
    return web.json_response({"ok": True})


@R.post("/api/film")
async def film(req):
    """Nimmt ein Video in Stücken von höchstens 8 MB an."""
    e, q = req.app["engine"], req.query
    try:
        part, total, year = int(q["teil"]), int(q["von"]), int(q["year"])
    except (KeyError, ValueError):
        raise web.HTTPBadRequest()
    if not re.fullmatch(r"[0-9a-f]{16}", q.get("id", "")) or q.get("art") not in ("mp4", "webm") or not 0 <= part < total <= 200:
        raise web.HTTPBadRequest()
    tmp, body = FILM / f"{q['id']}.teil", await req.read()
    size = tmp.stat().st_size if tmp.exists() else 0
    if part == 0:
        size = 0
        if not (body[4:8] == b"ftyp" or body[:4] == b"\x1a\x45\xdf\xa3"):
            raise web.HTTPUnsupportedMediaType()
    elif not tmp.exists():
        raise web.HTTPConflict()
    if size + len(body) > MAX_FILM:
        tmp.unlink(missing_ok=True)
        raise web.HTTPRequestEntityTooLarge(MAX_FILM, size + len(body))
    with open(tmp, "wb" if part == 0 else "ab") as f:
        f.write(body)
    if part == total - 1:
        name = f"{q['id']}.{q['art']}"
        tmp.rename(FILM / name)
        e.db.run("INSERT INTO films(file,name,year,size,created) VALUES(?,?,?,?,?)", name, re.sub(r"[^\w .-]", "", q.get("name", name))[:80], year, size + len(body), time.time())
        e.rev += 1
    return web.json_response({"ok": True})


@R.delete(r"/api/film/{id:\d+}")
async def film_delete(req):
    e, k = req.app["engine"], int(req.match_info["id"])
    r = e.db.one("SELECT file FROM films WHERE id=?", k)
    if not r:
        raise web.HTTPNotFound()
    e.db.run("DELETE FROM films WHERE id=?", k)
    (FILM / r["file"]).unlink(missing_ok=True)
    e.rev += 1
    return web.json_response({"ok": True})


@R.get(r"/filme/{name:[0-9a-f]{16}\.(mp4|webm)}")
async def film_file(req):
    r = req.app["engine"].db.one("SELECT name FROM films WHERE file=?", req.match_info["name"])
    if not r:
        raise web.HTTPNotFound()
    h = {"X-Content-Type-Options": "nosniff"}
    if "laden" in req.query:
        h["Content-Disposition"] = f'attachment; filename="{r["name"]}"'
    return web.FileResponse(FILM / req.match_info["name"], headers=h)


async def life(app):
    IMG.mkdir(parents=True, exist_ok=True)
    FILM.mkdir(exist_ok=True)
    for f in FILM.glob("*.teil"):     # abgebrochene Uploads
        f.unlink()
    f = DATA / "options.json"
    options = json.loads(f.read_text()) if f.exists() else {}
    async with ClientSession() as s:
        app["engine"] = Engine(Store(DATA / "reisen.db"), Lookup(s, IMG), s, options,
                               os.environ.get("HA_API", "http://supervisor/core/api"), os.environ.get("SUPERVISOR_TOKEN", ""))
        task = asyncio.create_task(app["engine"].loop())
        yield
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def make():
    app = web.Application(middlewares=[guard], client_max_size=15 * 1024 * 1024)
    app.add_routes(R)
    app.router.add_static("/static", STATIC)
    app.cleanup_ctx.append(life)
    return app


if __name__ == "__main__":
    web.run_app(make(), port=8099, access_log=None)
