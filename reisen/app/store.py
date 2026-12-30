"""SQLite-Ablage unter /data."""
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS points(person TEXT, ts REAL, lon REAL, lat REAL, acc REAL, PRIMARY KEY(person, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stays(person TEXT, start REAL, end REAL, lon REAL, lat REAL, home INT, place INT, PRIMARY KEY(person, start));
CREATE TABLE IF NOT EXISTS moves(person TEXT, start REAL, end REAL, km REAL, mode TEXT, mode_user TEXT, path TEXT, shared TEXT DEFAULT '[]', PRIMARY KEY(person, start));
CREATE TABLE IF NOT EXISTS towns(id INTEGER PRIMARY KEY, key TEXT UNIQUE, name TEXT, state TEXT, state_name TEXT, country TEXT, country_name TEXT,
  lon REAL, lat REAL, img TEXT, credit TEXT, link TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS places(id INTEGER PRIMARY KEY, zone TEXT, lon REAL, lat REAL, kind TEXT, name TEXT, user_name TEXT, user_kind TEXT,
  hidden INT DEFAULT 0, town INT, img TEXT, credit TEXT, link TEXT, text TEXT, nearby TEXT DEFAULT '[]', done INT DEFAULT 0, tries INT DEFAULT 0, retry REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS trips(start REAL PRIMARY KEY, title TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS photos(id INTEGER PRIMARY KEY, owner TEXT, file TEXT, created REAL);
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def all(self, sql, *a):
        return [dict(r) for r in self.db.execute(sql, a)]

    def one(self, sql, *a):
        r = self.db.execute(sql, a).fetchone()
        return dict(r) if r else None

    def run(self, sql, *a):
        with self.db:
            return self.db.execute(sql, a)

    def many(self, sql, rows):
        with self.db:
            self.db.executemany(sql, rows)

    def get(self, k, default=None):
        r = self.one("SELECT v FROM meta WHERE k=?", k)
        return json.loads(r["v"]) if r else default

    def put(self, k, v):
        self.run("INSERT OR REPLACE INTO meta VALUES(?,?)", k, json.dumps(v))
