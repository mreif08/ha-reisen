import asyncio
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path

from aiohttp import ClientSession, web

from .engine import Engine
from .lookup import Lookup
from .store import Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
DATA = Path(os.environ.get("DATA_DIR", "/data"))
STATIC = Path(__file__).parents[1] / "static"
IMG = DATA / "bilder"
OWNER = re.compile(r"^(place|town|trip):\d+$")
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


@R.post("/api/photo")
async def photo(req):
    e, owner = req.app["engine"], req.query.get("id", "")
    if not OWNER.match(owner):
        raise web.HTTPBadRequest()
    body = await req.read()
    if not (body[:3] == b"\xff\xd8\xff" and len(body) > 200):
        raise web.HTTPUnsupportedMediaType()
    name = f"p{secrets.token_hex(10)}.jpg"
    (IMG / name).write_bytes(body)
    if owner.startswith("trip:"):
        e.db.run("INSERT OR IGNORE INTO trips(start) VALUES(?)", int(owner[5:]))
    e.db.run("INSERT INTO photos(owner,file,created) VALUES(?,?,?)", owner, name, time.time())
    e.rev += 1
    return web.json_response({"ok": True, "file": name})


@R.delete(r"/api/photo/{id:\d+}")
async def photo_delete(req):
    e, k = req.app["engine"], int(req.match_info["id"])
    r = e.db.one("SELECT file FROM photos WHERE id=?", k)
    if not r:
        raise web.HTTPNotFound()
    e.db.run("DELETE FROM photos WHERE id=?", k)
    (IMG / r["file"]).unlink(missing_ok=True)
    e.rev += 1
    return web.json_response({"ok": True})


async def life(app):
    IMG.mkdir(parents=True, exist_ok=True)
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
