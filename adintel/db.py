import hashlib
import json
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, name TEXT, url TEXT UNIQUE, country TEXT);
CREATE TABLE IF NOT EXISTS competitors(id INTEGER PRIMARY KEY, client_id INTEGER REFERENCES clients(id),
  name TEXT, domain TEXT, type TEXT, score INTEGER, UNIQUE(client_id, domain));
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, client_id INTEGER REFERENCES clients(id), started_at TEXT, finished_at TEXT);
CREATE TABLE IF NOT EXISTS run_sources(run_id INTEGER REFERENCES runs(id), platform TEXT, target TEXT,
  status TEXT, ads INTEGER, message TEXT);
CREATE TABLE IF NOT EXISTS ads(id INTEGER PRIMARY KEY, platform TEXT, ad_id TEXT, source_url TEXT, advertiser TEXT,
  advertiser_id TEXT, format TEXT, copy TEXT, headline TEXT, cta TEXT, landing_url TEXT, first_shown TEXT, last_shown TEXT,
  is_active INTEGER, variations INTEGER, likes INTEGER, ctr_rank TEXT, budget_level TEXT, video_url TEXT, raw TEXT,
  first_seen TEXT, last_seen TEXT, UNIQUE(platform, ad_id));
CREATE TABLE IF NOT EXISTS competitor_ads(competitor_id INTEGER REFERENCES competitors(id), ad INTEGER REFERENCES ads(id),
  PRIMARY KEY(competitor_id, ad));
CREATE TABLE IF NOT EXISTS client_ads(client_id INTEGER REFERENCES clients(id), ad INTEGER REFERENCES ads(id),
  PRIMARY KEY(client_id, ad));
CREATE TABLE IF NOT EXISTS ad_history(ad INTEGER REFERENCES ads(id), run_id INTEGER REFERENCES runs(id), seen_at TEXT,
  last_shown TEXT, is_active INTEGER, variations INTEGER, likes INTEGER, copy_hash TEXT, PRIMARY KEY(ad, run_id));
CREATE TABLE IF NOT EXISTS media(id INTEGER PRIMARY KEY, ad INTEGER REFERENCES ads(id), kind TEXT, path TEXT, sha256 TEXT,
  source_url TEXT, saved_at TEXT, UNIQUE(ad, sha256));
CREATE TABLE IF NOT EXISTS opinions(client_id INTEGER REFERENCES clients(id), ad INTEGER REFERENCES ads(id), concept TEXT,
  relevant INTEGER, hook TEXT, angle TEXT, offer TEXT, audience TEXT, destination TEXT, why TEXT, weakness TEXT, beat TEXT,
  confidence REAL, made_at TEXT, PRIMARY KEY(client_id, ad));
CREATE TABLE IF NOT EXISTS insights(id INTEGER PRIMARY KEY, client_id INTEGER REFERENCES clients(id), kind TEXT, title TEXT,
  body TEXT, competitor TEXT, ads TEXT, confidence REAL, made_at TEXT);
CREATE TABLE IF NOT EXISTS pages(client_id INTEGER REFERENCES clients(id), url TEXT, domain TEXT, title TEXT, signals TEXT,
  text TEXT, read_at TEXT, PRIMARY KEY(client_id, url));
"""
# columns added after the first release: (table, column, type)
ADDED = [("clients", "phrases", "TEXT DEFAULT '[]'"), ("clients", "profile", "TEXT"), ("clients", "archived", "INTEGER DEFAULT 0"),
         ("competitors", "meta_query", "TEXT"), ("competitors", "status", "TEXT DEFAULT 'proposed'"), ("competitors", "parts", "TEXT"),
         ("competitors", "reason", "TEXT"), ("competitors", "evidence", "TEXT"), ("competitors", "social", "TEXT"),
         ("runs", "kind", "TEXT"), ("run_sources", "truncated", "INTEGER DEFAULT 0"), ("run_sources", "competitor_id", "INTEGER"),
         ("opinions", "dna", "TEXT"), ("ad_history", "copy", "TEXT"), ("ad_history", "landing_url", "TEXT"), ("ads", "text_from", "TEXT"),
         ("ads", "shown_days", "INTEGER"), ("ads", "added_by", "TEXT DEFAULT 'collector'")]
FIELDS = ("source_url advertiser advertiser_id format copy headline cta landing_url first_shown last_shown "
          "is_active variations likes ctr_rank budget_level video_url text_from shown_days added_by").split()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path):
    con = sqlite3.connect(path, timeout=15)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    for table, col, kind in ADDED:
        if col not in [r["name"] for r in con.execute(f"PRAGMA table_info({table})")]:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
    con.commit()
    return con


def upsert_client(con, c, phrases=None):
    """Fields that are not given keep the value they had."""
    j = lambda v: json.dumps(v, ensure_ascii=False) if v is not None else None
    con.execute("INSERT INTO clients(name,url,country,phrases,profile) VALUES(?,?,?,COALESCE(?,'[]'),?) ON CONFLICT(url) DO UPDATE SET "
                "name=excluded.name, country=excluded.country, phrases=COALESCE(?,phrases), profile=COALESCE(excluded.profile,profile), archived=0",
                (c["name"], c["url"], c["country"], j(phrases), j(c.get("profile")), j(phrases)))
    return con.execute("SELECT id FROM clients WHERE url=?", (c["url"],)).fetchone()[0]


def upsert_competitor(con, client_id, c):
    j = lambda k: json.dumps(c[k], ensure_ascii=False) if c.get(k) else None
    con.execute("INSERT INTO competitors(client_id,name,domain,type,score,meta_query,status,parts,reason,evidence,social) VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(client_id,domain) DO UPDATE SET name=excluded.name, type=excluded.type, score=excluded.score, meta_query=excluded.meta_query, "
                "parts=excluded.parts, reason=excluded.reason, evidence=excluded.evidence, social=excluded.social",
                (client_id, c["name"], c["domain"], c.get("type"), c.get("score"), c.get("meta_query") or c["name"], c.get("status", "proposed"),
                 j("parts"), c.get("reason"), j("evidence"), c.get("social")))
    return con.execute("SELECT id FROM competitors WHERE client_id=? AND domain=?", (client_id, c["domain"])).fetchone()[0]


def new_run(con, client_id, kind):
    return con.execute("INSERT INTO runs(client_id,started_at,kind) VALUES(?,?,?)", (client_id, now(), kind)).lastrowid


def end_run(con, run):
    con.execute("UPDATE runs SET finished_at=? WHERE id=?", (now(), run))
    con.commit()


def save_ad(con, ad, run_id, client_id, competitor_id=None):
    """Insert or refresh one ad. A field missing this time never erases a value saved earlier."""
    t = now()
    vals = [getattr(ad, f) for f in FIELDS]
    con.execute(
        f"INSERT INTO ads(platform,ad_id,{','.join(FIELDS)},raw,first_seen,last_seen) VALUES({','.join('?' * (len(FIELDS) + 5))}) "
        "ON CONFLICT(platform,ad_id) DO UPDATE SET "
        + ",".join(f"{f}=COALESCE(excluded.{f},{f})" for f in FIELDS) + ",raw=excluded.raw,last_seen=excluded.last_seen",
        [ad.platform, ad.ad_id, *vals, json.dumps(ad.raw, ensure_ascii=False), t, t])
    pk = con.execute("SELECT id FROM ads WHERE platform=? AND ad_id=?", (ad.platform, ad.ad_id)).fetchone()[0]
    con.execute("INSERT OR IGNORE INTO client_ads VALUES(?,?)", (client_id, pk))
    if competitor_id:
        con.execute("INSERT OR IGNORE INTO competitor_ads VALUES(?,?)", (competitor_id, pk))
    h = hashlib.sha256((ad.copy or "").encode()).hexdigest()[:16] if ad.copy else None
    con.execute("INSERT OR REPLACE INTO ad_history(ad,run_id,seen_at,last_shown,is_active,variations,likes,copy_hash,copy,landing_url) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (pk, run_id, t, ad.last_shown, ad.is_active, ad.variations, ad.likes, h, ad.copy, ad.landing_url))
    con.commit()
    return pk
