"""Move one client between the shared online page and a fresh computer.
queue: check the requests people sent. apply: put one into the local database. restore/pack: load and write a client's files."""
import base64
import io
import json
import re
import sys
from pathlib import Path

from . import db
from .cli import DATA, domain_of, open_db

KINDS = {"new", "refresh", "analyze", "competitor", "paste", "links", "files"}
CHUNK = 2_600_000   # characters of pictures in one file, so that one read can return it
TABLES = {"clients": "id=:c", "competitors": "client_id=:c", "runs": "client_id=:c", "run_sources": "run_id IN (SELECT id FROM runs WHERE client_id=:c)",
          "ads": "id IN (SELECT ad FROM client_ads WHERE client_id=:c)", "competitor_ads": "competitor_id IN (SELECT id FROM competitors WHERE client_id=:c)",
          "client_ads": "client_id=:c", "ad_history": "run_id IN (SELECT id FROM runs WHERE client_id=:c)",
          "media": "ad IN (SELECT ad FROM client_ads WHERE client_id=:c)", "opinions": "client_id=:c", "insights": "client_id=:c", "pages": "client_id=:c"}
WEB = Path(__file__).parent / "web"


def slug(domain):
    return re.sub(r"[^a-z0-9]+", "-", domain.lower()).strip("-")


def documents(path):
    """Documents as the database tool saved them: one JSON object per line, or one JSON list."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        found = json.loads(text)
        found = found.get("documents") or found.get("docs") or [found] if isinstance(found, dict) else found
    except ValueError:
        found = [json.loads(x) for x in text.splitlines() if x.startswith("{")]
    return [d for d in found if isinstance(d, dict) and isinstance(d.get("data"), dict)]


def check(doc):
    """Only known fields in known shapes. People type these, so nothing here is trusted."""
    from .server import COUNTRIES, PLATFORMS, clean_domain
    d, kind = doc["data"], doc["data"].get("kind")
    if kind not in KINDS:
        raise ValueError("unknown kind")
    dom = clean_domain(str(d.get("url") or ""))
    out = {"id": str(doc["id"]), "kind": kind, "domain": dom, "slug": slug(dom), "version": doc.get("version")}
    if kind == "new":
        out["country"] = d.get("country") if d.get("country") in COUNTRIES else "SA"
        out["links"] = [clean_domain(str(x)) for x in (d.get("links") or [])[:5] if str(x).strip()]
    if kind == "competitor":
        out["add"] = clean_domain(str(d.get("add") or ""))
    if kind in ("paste", "links", "files"):
        out["platform"] = d.get("platform") if d.get("platform") in PLATFORMS else "other"
        out["competitor"] = clean_domain(str(d["competitor"])) if d.get("competitor") else None
    if kind == "paste":
        out["text"] = str(d.get("text") or "")[:400_000]
    if kind == "links":
        out["links"] = [u for u in map(str, (d.get("links") or [])[:50]) if re.fullmatch(r"https://(www\.)?tiktok\.com/@[\w.]+/video/\d+", u)]
    if kind == "files":
        out["assets"] = [a for a in map(str, (d.get("assets") or [])[:50]) if re.fullmatch(r"[\w.-]{6,120}", a)]
    return out


def queue(a):
    for doc in documents(a.file):
        if doc["data"].get("status") != "waiting":
            continue
        try:
            r = check(doc)
            r.pop("text", None)
            print(json.dumps(r, ensure_ascii=False))
        except ValueError as e:
            print(json.dumps({"id": str(doc.get("id")), "refused": str(e)}, ensure_ascii=False))


def apply(a):
    from .server import add_manual, add_pasted, save_file, set_competitor, start
    doc = next((d for d in documents(a.file) if str(d.get("id")) == a.id), None)
    if not doc:
        sys.exit("no such request")
    try:
        r, con = check(doc), open_db()
        cid = next((c["id"] for c in con.execute("SELECT id,url FROM clients") if domain_of(c["url"]) == r["domain"]), None)
        if r["kind"] == "new":
            start(con, {"url": r["domain"], "country": r["country"], "links": r["links"]})
        elif not cid:
            sys.exit("restore this client first")
        elif r["kind"] == "competitor":
            set_competitor(con, {"client": cid, "domain": r["add"]})
        elif r["kind"] in ("paste", "links", "files"):
            comp = con.execute("SELECT id FROM competitors WHERE client_id=? AND domain=?", (cid, r["competitor"])).fetchone()
            base = {"client": cid, "competitor": comp["id"] if comp else None, "platform": r["platform"]}
            if r["kind"] == "paste":
                found = [x["ad_id"] for x in add_pasted(con, {**base, "text": r["text"], "preview": True})["ads"]]
                off = set(map(str, doc["data"].get("skip") or []))
                add_pasted(con, {**base, "text": r["text"], "keep": [i for i in found if i not in off]})
            for u in r["links"] if r["kind"] == "links" else []:
                add_manual(con, {**base, "platform": "tiktok", "format": "video", "url": u})
            for f in a.pictures if r["kind"] == "files" else []:
                import hashlib
                data = Path(f).read_bytes()
                save_file(con, add_manual(con, {**base, "file": hashlib.sha256(data).hexdigest()})["id"], data)
        con.commit()
    except ValueError as e:
        sys.exit(f"refused: {e}")
    print("applied", r["kind"], r["domain"])


def approve(a):
    con = open_db()
    n = con.execute("UPDATE competitors SET status='approved' WHERE status='proposed'").rowcount
    con.commit()
    print("approved", n)


def overrides(a):
    """Competitors that people removed or brought back on the page."""
    con, n = open_db(), 0
    for doc in documents(a.file):
        for dom, status in (doc["data"].get("status") or {}).items():
            if status in ("approved", "removed"):
                n += con.execute("UPDATE competitors SET status=? WHERE domain=?", (status, str(dom).replace("|", "."))).rowcount
    con.commit()
    print("set", n)


def shown(items):
    """The pictures the app shows for one ad."""
    whole = [m for m in items if m["whole"]][:1]
    return whole or [m for k in ("upload", "screenshot", "preview", "image") for m in items if m["kind"] == k][:3]


def small(path):
    raw = path.read_bytes()
    if raw[8:12] == b"WEBP" and len(raw) < 150_000:   # packed before: do not lose quality again
        return raw
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    im.thumbnail((900, 1400))
    out = io.BytesIO()
    im.save(out, "WEBP", quality=74, method=5)
    return out.getvalue()


def pack(a):
    from .server import client_data
    con, out = open_db(), Path(a.out)
    c = next((c for c in con.execute("SELECT id,url FROM clients") if domain_of(c["url"]) == domain_of(a.client)), None)
    if not c:
        sys.exit(f"No client {a.client} in the database")
    (out / "data").mkdir(parents=True, exist_ok=True)
    s, d = slug(domain_of(c["url"])), client_data(con, c["id"])
    lines, size, files, seen = [], 0, [], set()

    def flush():
        nonlocal lines, size
        if lines:
            files.append(f"data/{s}.pics{len(files) + 1}.json")
            (out / files[-1]).write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf-8")
            lines, size = [], 0
    for ad in d["ads"]:
        ad["media"] = [m for m in shown(ad["media"]) if (DATA / "media" / m["path"]).is_file()]
        for m in ad["media"]:
            if m["path"] in seen:
                continue
            seen.add(m["path"])
            line = json.dumps({"p": m["path"], "b": base64.b64encode(small(DATA / "media" / m["path"])).decode()})
            if size + len(line) > CHUNK:
                flush()
            lines.append(line)
            size += len(line)
    flush()
    d.update(pics=files, running=False, failure=None, progress=None)
    write = lambda name, v: (out / name).write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    write(f"data/{s}.json", d)
    state = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t} WHERE {w}", {"c": c["id"]})] for t, w in TABLES.items()}
    write(f"data/{s}.state.json", state)
    names = [f"data/{s}.json", f"data/{s}.state.json", *files]
    print(json.dumps({"files": names, "path": f"clients/{s}", "doc": {"name": d["client"]["name"], "url": d["client"]["url"], "ads": len(d["ads"]),
                      "competitors": sum(x["status"] != "removed" for x in d["competitors"]), "insights": len(d["insights"]), "files": names, "updated": db.now()}}, ensure_ascii=False, indent=1))


def restore(a):
    """Load the files that pack wrote, into an empty database."""
    con = open_db()
    con.execute("PRAGMA foreign_keys=OFF")
    for f in a.files:
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        if isinstance(d, list):
            for x in d:
                p = (DATA / "media" / x["p"]).resolve()
                if p.is_relative_to((DATA / "media").resolve()):
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(base64.b64decode(x["b"]))
            continue
        for t in TABLES:
            cols = {r["name"] for r in con.execute(f"PRAGMA table_info({t})")}
            for row in d.get(t, []):
                k = [c for c in row if c in cols]
                con.execute(f"INSERT OR REPLACE INTO {t}({','.join(k)}) VALUES({','.join('?' * len(k))})", [row[c] for c in k])
    con.commit()
    print("restored", con.execute("SELECT count(*) FROM ads").fetchone()[0], "ads")


def site(a):
    """The page itself, ready to publish."""
    import shutil
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for f in ("app.js", "style.css", "icon.svg", "online/index.html", "online/online.js"):
        shutil.copy(WEB / f, out / Path(f).name)
    shutil.copytree(WEB / "fonts", out / "fonts", dirs_exist_ok=True)
    print("wrote", out)
