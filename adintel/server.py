"""Local web app. Listens on this computer only."""
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import brain, db, media, paste
from .cli import DATA, ROOT, domain_of
from .schema import Ad

WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2",
         ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4"}
DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9-]{1,63}\.)+[a-z][a-z0-9-]{1,62}$")
PLATFORMS = ("meta", "tiktok", "snapchat", "linkedin", "pinterest", "x", "telegram", "chatgpt", "google", "youtube", "other")
COUNTRIES = ("SA", "AE", "KW", "QA", "BH", "OM", "EG", "JO")
MAGIC = ((b"\x89PNG", "png", "upload"), (b"\xff\xd8", "jpg", "upload"), (b"RIFF", "webp", "upload"))
job = {"proc": None, "client": None}
lock = threading.Lock()


def clean_domain(text):
    d = domain_of(str(text).strip().lower())
    try:
        d = d.encode("idna").decode()
    except UnicodeError:
        d = ""
    if not DOMAIN.match(d):
        raise ValueError("اللينك مش مظبوط. اكتبه بالشكل ده: example.com")
    return d


def days(ad):
    """Days from the first to the last date the source shows. An ad reported as active runs until today."""
    if not ad["first_shown"]:
        return None
    end = date.today().isoformat() if ad["is_active"] else ad["last_shown"]
    return max(1, (date.fromisoformat(end) - date.fromisoformat(ad["first_shown"])).days + 1) if end else None


def running():
    return bool(job["proc"] and job["proc"].poll() is None)


def failure(cid):
    """Why the last job of this client died before it could write anything to the database."""
    if job["client"] == cid and job["proc"] and job["proc"].poll():
        lines = [x for x in (DATA / "collect.log").read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        return lines[-1][:300] if lines else "التجميع وقف من غير سبب واضح"


def progress(cid):
    try:
        d = json.loads((DATA / "progress.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if d["client"] == cid else None


def search_links(name, domain, query, country, social=None):
    """Public pages a person can open to look for this competitor's ads."""
    return {"meta": "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&media_type=all&search_type=keyword_unordered"
                    f"&country={country}&q={quote(query or name)}",
            "google": f"https://adstransparency.google.com/?region={country}&domain={quote(domain)}",
            "linkedin": f"https://www.linkedin.com/ad-library/search?accountOwner={quote(query or name)}",
            "tiktok": f"https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en?period=30&region={country}",
            **{k: u for k, u in (social or {}).items()}}


def load_ads(con, cid):
    ads, groups = [], {}
    media_by = {}
    for m in con.execute("SELECT ad,kind,path,sha256,source_url LIKE '%/simgad/%' AS whole FROM media WHERE ad IN (SELECT ad FROM client_ads WHERE client_id=?) ORDER BY id", (cid,)):
        media_by.setdefault(m["ad"], []).append({"kind": m["kind"], "path": m["path"], "whole": m["whole"], "sha": m["sha256"]})
    opinions = {r["ad"]: dict(r) for r in con.execute("SELECT * FROM opinions WHERE client_id=?", (cid,))}
    for r in con.execute("""SELECT a.*, c.id comp_id, c.name comp FROM client_ads x JOIN ads a ON a.id=x.ad
            LEFT JOIN competitor_ads ca ON ca.ad=a.id AND ca.competitor_id IN (SELECT id FROM competitors WHERE client_id=x.client_id)
            LEFT JOIN competitors c ON c.id=ca.competitor_id
            WHERE x.client_id=? AND COALESCE(c.status,'')<>'removed' GROUP BY a.id""", (cid,)):
        a = {k: r[k] for k in r.keys() if k != "raw"}
        a["days"] = days(a)
        a["media"] = media_by.get(r["id"], [])
        o = opinions.get(r["id"])
        a["opinion"] = {k: o[k] for k in (*brain.OPINION, "confidence", "relevant")} | {"dna": json.loads(o["dna"]) if o["dna"] else None} if o else None
        key = ("concept", a["comp_id"], o["concept"]) if o else next((("image", a["comp_id"], m["sha"]) for m in a["media"] if m["whole"]), ("ad", a["id"]))
        groups.setdefault(key, []).append(a["id"])
        a["group"] = key
        ads.append(a)
    for a in ads:
        same = groups[a.pop("group")]
        a["repeats"], a["same"] = len(same), [i for i in same if i != a["id"]]
        a["signal"] = brain.signal(min(a["shown_days"] or a["days"] or 0, a["days"] or 0), a["variations"], a["repeats"] if a["opinion"] else None)
    return ads


def changes(con, cid):
    """Compare each competitor's last two complete looks at the source."""
    out = []
    for c in con.execute("SELECT id,name FROM competitors WHERE client_id=? AND status<>'removed'", (cid,)):
        looks = con.execute("SELECT s.run_id, s.truncated, r.started_at FROM run_sources s JOIN runs r ON r.id=s.run_id "
                            "WHERE s.competitor_id=? AND s.status='ok' ORDER BY s.run_id DESC LIMIT 2", (c["id"],)).fetchall()
        if len(looks) < 2:
            continue
        new, old = ({r["ad"]: r for r in con.execute("SELECT h.* FROM ad_history h JOIN competitor_ads x ON x.ad=h.ad WHERE x.competitor_id=? AND h.run_id=?",
                    (c["id"], k["run_id"]))} for k in looks)
        out.append({"comp": c["name"], "since": looks[1]["started_at"], "until": looks[0]["started_at"], "added": [i for i in new if i not in old],
                    "gone": [] if looks[0]["truncated"] else [i for i in old if i not in new], "truncated": bool(looks[0]["truncated"]),
                    "text": [{"ad": i, "old": old[i]["copy"], "new": new[i]["copy"]} for i in new
                             if i in old and old[i]["copy"] and new[i]["copy"] and old[i]["copy"] != new[i]["copy"]]})
    return out


def client_data(con, cid):
    c = con.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone()
    if not c:
        raise ValueError("العميل مش موجود")
    j = lambda v, d: json.loads(v) if v else d
    runs = [dict(r) for r in con.execute("SELECT * FROM runs WHERE client_id=? AND kind IS NOT 'manual' ORDER BY id DESC LIMIT 15", (cid,))]
    for r in runs:
        r["log"] = [dict(x) for x in con.execute("SELECT platform,target,status,ads,message,truncated FROM run_sources WHERE run_id=? ORDER BY rowid", (r["id"],))]
    pages = {}
    for p in con.execute("SELECT url,domain,title,signals,read_at FROM pages WHERE client_id=? ORDER BY read_at", (cid,)):
        pages.setdefault(p["domain"], []).append({"url": p["url"], "title": p["title"], "read_at": p["read_at"], **j(p["signals"], {})})
    comps = []
    for x in con.execute("SELECT c.*, (SELECT count(*) FROM competitor_ads WHERE competitor_id=c.id) ads FROM competitors c WHERE client_id=? ORDER BY score IS NULL, score DESC", (cid,)):
        x = dict(x)
        found = [u for p in pages.get(x["domain"], []) for u in p.get("social", [])]
        social = {k: next((u for u in found if re.search(rf"//(www\.)?{site}\.com/", u)), None) for k, site in (("facebook_page", "facebook"), ("tiktok_page", "tiktok"))}
        x.update(parts=j(x["parts"], None), evidence=j(x["evidence"], []), pages=pages.get(x["domain"], []),
                 search=search_links(x["name"], x["domain"], x["meta_query"], c["country"], {k: u for k, u in social.items() if u}))
        comps.append(x)
    return {"client": {k: c[k] for k in ("id", "name", "url", "country")} | {"profile": j(c["profile"], None), "phrases": j(c["phrases"], []), "pages": pages.get(domain_of(c["url"]), [])},
            "competitors": comps, "ads": load_ads(con, cid), "runs": runs, "changes": changes(con, cid),
            "insights": [dict(r) | {"ads": json.loads(r["ads"])} for r in con.execute("SELECT * FROM insights WHERE client_id=? ORDER BY id", (cid,))],
            "weights": brain.WEIGHTS, "running": running() and job["client"] == cid, "failure": failure(cid), "progress": progress(cid), "today": date.today().isoformat()}


def start(con, d):
    dom = clean_domain(d.get("url", ""))
    if d.get("country", "SA") not in COUNTRIES:
        raise ValueError("البلد غير معروفة")
    links = [clean_domain(x) for x in d.get("links", []) if str(x).strip()]
    for r in con.execute("SELECT id,url FROM clients"):
        if domain_of(r["url"]) == dom:
            cid = r["id"]
            con.execute("UPDATE clients SET archived=0 WHERE id=?", (cid,))
            break
    else:
        cid = db.upsert_client(con, {"name": dom, "url": f"https://{dom}/", "country": d.get("country", "SA")})
    for x in links:
        add_competitor(con, cid, x, dom)
    con.commit()
    return {"id": cid}


def set_client(con, d):
    con.execute("UPDATE clients SET archived=? WHERE id=?", (1 if d.get("archived") else 0, int(d["client"])))
    con.commit()
    return {"ok": True}


def add_competitor(con, cid, dom, client_dom):
    if dom == client_dom:
        raise ValueError("ده موقع العميل نفسه")
    con.execute("INSERT INTO competitors(client_id,name,domain,type,meta_query,status) VALUES(?,?,?,'added',?,'approved') "
                "ON CONFLICT(client_id,domain) DO UPDATE SET status='approved'", (cid, dom, dom, dom.split(".")[0]))


def set_competitor(con, d):
    cid = int(d["client"])
    if "domain" in d:
        c = con.execute("SELECT url FROM clients WHERE id=?", (cid,)).fetchone()
        if not c:
            raise ValueError("العميل مش موجود")
        add_competitor(con, cid, clean_domain(d["domain"]), domain_of(c["url"]))
    elif d.get("approve_all"):
        con.execute("UPDATE competitors SET status='approved' WHERE client_id=? AND status='proposed'", (cid,))
    elif d.get("status") in ("approved", "removed", "proposed"):
        con.execute("UPDATE competitors SET status=? WHERE id=? AND client_id=?", (d["status"], int(d["id"]), cid))
    else:
        raise ValueError("طلب غير معروف")
    con.commit()
    return {"ok": True}


def run_job(con, d, command, *extra, free=False):
    c = con.execute("SELECT id,url FROM clients WHERE id=?", (int(d["client"]),)).fetchone()
    if not c:
        raise ValueError("العميل مش موجود")
    if not free and not con.execute("SELECT 1 FROM competitors WHERE client_id=? AND status='approved'", (c["id"],)).fetchone():
        raise ValueError("اعتمد منافس واحد على الأقل الأول")
    with lock:
        if running():
            raise ValueError("فيه تجميع شغال دلوقتي. استنى لما يخلص")
        with open(DATA / "collect.log", "w") as out:
            job.update(client=c["id"], proc=subprocess.Popen([sys.executable, "-m", "adintel", command, domain_of(c["url"]), *extra], cwd=ROOT, stdout=out, stderr=out))
    return {"ok": True}


def http_url(text):
    text = str(text or "").strip()
    if text and (urlparse(text).scheme not in ("http", "https") or not urlparse(text).hostname):
        raise ValueError("اللينك لازم يبدأ بـ https://")
    return text or None


def add_manual(con, d):
    """An ad a person found. Everything typed here is marked as entered by a person."""
    cid = int(d["client"])
    comp = con.execute("SELECT id,name FROM competitors WHERE id=? AND client_id=?", (int(d["competitor"]), cid)).fetchone() if d.get("competitor") else None
    url, file = http_url(d.get("url")), re.sub(r"[^0-9a-f]", "", str(d.get("file") or ""))[:64]
    if d.get("platform") not in PLATFORMS:
        raise ValueError("اختار المنصة")
    if not url and not file:
        raise ValueError("حط لينك الإعلان أو صورته")
    text = {k: (str(d.get(k) or "").strip()[:4000] or None) for k in ("copy", "headline", "cta", "advertiser")}
    first = str(d.get("first_shown") or "").strip() or None
    if first and date.fromisoformat(first) > date.today():
        raise ValueError("تاريخ البداية لسه ماجاش")
    m = re.search(r"facebook\.com/ads/library/.*[?&]id=(\d+)|tiktok\.com/@[\w.]+/video/(\d+)", url or "")
    ad_id = (m[1] or m[2]) if m else "m-" + hashlib.sha256((url or file).encode()).hexdigest()[:20]
    ad = Ad(d["platform"], ad_id, url, format=d.get("format") if d.get("format") in ("text", "image", "video", "carousel") else None,
            landing_url=http_url(d.get("landing_url")), first_shown=first, is_active=True if d.get("active") else None,
            video_url=url if m and m[2] else None, text_from="person" if text["copy"] else None, added_by="person", **(text | {"advertiser": text["advertiser"] or (comp["name"] if comp else None)}))
    run = db.new_run(con, cid, "manual")
    pk = db.save_ad(con, ad, run, cid, comp["id"] if comp else None)
    db.end_run(con, run)
    return {"id": pk}


def add_pasted(con, d):
    """Ads from text a person copied from the Meta Ad Library page. preview only reads the text back."""
    cid, ads = int(d["client"]), paste.meta(str(d.get("text") or ""))
    if not ads:
        raise ValueError("مالقيناش إعلانات في النص. انسخ صفحة مكتبة إعلانات Meta كلها، لازم يكون فيها رقم المكتبة لكل إعلان")
    if d.get("preview"):
        return {"ads": [{k: getattr(a, k) for k in ("ad_id", "advertiser", "copy", "headline", "cta", "first_shown", "is_active", "variations")} for a in ads]}
    keep, comp = set(map(str, d.get("keep") or [])), None
    if d.get("competitor"):
        comp = con.execute("SELECT id FROM competitors WHERE id=? AND client_id=?", (int(d["competitor"]), cid)).fetchone()
    run = db.new_run(con, cid, "manual")
    pks = [db.save_ad(con, a, run, cid, comp["id"] if comp else None) for a in ads if a.ad_id in keep]
    db.end_run(con, run)
    return {"saved": len(pks)}


def save_file(con, ad, data, root=None):
    if not con.execute("SELECT 1 FROM ads WHERE id=? AND added_by='person'", (ad,)).fetchone():
        raise ValueError("الإعلان مش موجود")
    ext, kind = next(((e, k) for sig, e, k in MAGIC if data.startswith(sig)), ("mp4", "video") if data[4:8] == b"ftyp" else (None, None))
    if not ext:
        # an ad that only had this file would stay empty, so it goes with it
        if not con.execute("SELECT 1 FROM ads a LEFT JOIN media m ON m.ad=a.id WHERE a.id=? AND (a.source_url IS NOT NULL OR m.id IS NOT NULL)", (ad,)).fetchone():
            for table, col in (("ad_history", "ad"), ("client_ads", "ad"), ("competitor_ads", "ad"), ("ads", "id")):
                con.execute(f"DELETE FROM {table} WHERE {col}=?", (ad,))
            con.commit()
        raise ValueError("الملف لازم يكون PNG أو JPG أو WebP أو MP4")
    media._store(con, root or DATA / "media", ad, data, ext, kind, None)
    return {"ok": True}


def export(con, cid):
    """Every ad as a spreadsheet. A leading quote stops Excel from running text that looks like a formula."""
    cols = ("id", "comp", "platform", "format", "advertiser", "headline", "copy", "cta", "landing_url", "source_url", "first_shown", "last_shown",
            "days", "shown_days", "variations", "repeats", "likes", "ctr_rank", "budget_level", "text_from", "added_by", "last_seen")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([*cols, "signal", *("ai_" + k for k in brain.OPINION), "ai_confidence"])
    for a in load_ads(con, cid):
        o = a["opinion"] or {}
        row = [a[k] for k in cols] + [(a["signal"] or {}).get("score")] + [o.get(k) for k in brain.OPINION] + [o.get("confidence")]
        w.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v for v in row])
    return ("\ufeff" + out.getvalue()).encode()


POST = {"/api/start": start, "/api/client": set_client, "/api/competitor": set_competitor, "/api/manual": add_manual, "/api/paste": add_pasted,
        "/api/auto": lambda con, d: run_job(con, d, "auto", *(["--only", "analyze"] if d.get("only") == "analyze" else ["--again"] if d.get("again") else []), free=True),
        "/api/collect": lambda con, d: run_job(con, d, "collect"), "/api/enrich": lambda con, d: run_job(con, d, "enrich")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype="application/json; charset=utf-8", extra=()):
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"),
                     ("Content-Security-Policy", "default-src 'self'; frame-src https://www.youtube-nocookie.com https://www.tiktok.com; frame-ancestors 'none'"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def data(self, obj, code=200):
        self.reply(code, json.dumps(obj, ensure_ascii=False).encode(), extra=(("Cache-Control", "no-store"),))

    def local(self):
        """Refuse other sites that point a browser at this server."""
        port = self.server.server_port
        ok = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in ok and (not origin or urlparse(origin).netloc in ok)

    def file(self, root, rel):
        p = (root / unquote(rel)).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file() or p.suffix not in TYPES:
            return self.data({"error": "not found"}, 404)
        body, code, extra = p.read_bytes(), 200, [("Accept-Ranges", "bytes")]
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if m and int(m[1]) < len(body):
            a, b = int(m[1]), min(int(m[2] or len(body) - 1), len(body) - 1)
            extra.append(("Content-Range", f"bytes {a}-{b}/{len(body)}"))
            body, code = body[a:b + 1], 206
        self.reply(code, body, TYPES[p.suffix], extra)

    def handle_api(self, fn):
        con = db.connect(DATA / "ads.db")
        try:
            self.data(fn(con))
        except (ValueError, KeyError, TypeError) as e:
            self.data({"error": str(e)}, 400)
        finally:
            con.close()

    def do_GET(self):
        if not self.local():
            return self.data({"error": "forbidden"}, 403)
        u = urlparse(self.path)
        if u.path == "/api/clients":
            return self.handle_api(lambda con: [dict(r) for r in con.execute(
                "SELECT c.id,c.name,c.url,c.archived,(SELECT count(*) FROM client_ads WHERE client_id=c.id) ads FROM clients c ORDER BY c.id DESC")])
        if u.path == "/api/client":
            return self.handle_api(lambda con: client_data(con, int(parse_qs(u.query).get("id", ["0"])[0])))
        if u.path == "/api/export.csv":
            con = db.connect(DATA / "ads.db")
            try:
                body = export(con, int(parse_qs(u.query).get("id", ["0"])[0]))
            finally:
                con.close()
            return self.reply(200, body, "text/csv; charset=utf-8", (("Content-Disposition", 'attachment; filename="ads.csv"'),))
        if u.path.startswith("/media/"):
            return self.file(DATA / "media", u.path[7:])
        self.file(WEB, u.path[1:] or "index.html")

    def do_POST(self):
        fn = POST.get(self.path)
        size = int(self.headers.get("Content-Length") or 0)
        m = re.fullmatch(r"/api/file\?ad=(\d+)", self.path)
        if m:   # the custom header cannot be sent by another site without permission
            if not self.local() or self.headers.get("X-Adintel") != "1" or not 0 < size <= media.MAX_BYTES:
                return self.data({"error": "الملف كبير أو مش مسموح"}, 403)
            body = self.rfile.read(size)
            return self.handle_api(lambda con: save_file(con, int(m[1]), body))
        if not self.local() or self.headers.get("Content-Type", "").split(";")[0] != "application/json" or not fn or size > 2_000_000:
            return self.data({"error": "forbidden"}, 403)
        try:
            body = json.loads(self.rfile.read(size))
            assert isinstance(body, dict)
        except (ValueError, AssertionError):
            return self.data({"error": "bad request"}, 400)
        self.handle_api(lambda con: fn(con, body))


def repeat(every):
    """While the app is open, collect again for clients whose last collection is older than this many days."""
    while True:
        con = db.connect(DATA / "ads.db")
        limit = (datetime.now(timezone.utc) - timedelta(days=every)).isoformat(timespec="seconds")
        try:
            r = con.execute("SELECT client_id FROM runs JOIN clients c ON c.id=client_id WHERE kind='collect' AND NOT c.archived "
                            "GROUP BY client_id HAVING max(started_at)<? LIMIT 1", (limit,)).fetchone()
            if r and not running():
                run_job(con, {"client": r["client_id"]}, "collect")
        except ValueError:
            pass
        finally:
            con.close()
        time.sleep(600)


def run(port, every=0, browser=False):
    DATA.mkdir(exist_ok=True)
    db.connect(DATA / "ads.db").close()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"http://localhost:{srv.server_port}", flush=True)
    if every:
        threading.Thread(target=repeat, args=(every,), daemon=True).start()
    if browser:
        import webbrowser
        webbrowser.open(f"http://localhost:{srv.server_port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
