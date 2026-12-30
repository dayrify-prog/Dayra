"""python -m adintel auto X                        everything: competitors, ads and analysis (needs Claude Code)
python -m adintel serve                         open the app on http://localhost:8765
python -m adintel read-site URL [--client X]     what a page sells and how people buy
python -m adintel import-client FILE.json        save a client, its profile and competitors
python -m adintel collect X [--all]              collect ads (X is the client's domain or a client file)
python -m adintel enrich X                       variation counts and full renderings, a few ads at a time
python -m adintel tasks X                        ads that still need an opinion, with picture sheets
python -m adintel import-analysis X FILE.json    save readings, opinions and insights
python -m adintel add X --url ... --image ...    add an ad by hand
python -m adintel report X --out FILE.pdf        the Arabic report
python -m adintel show X | backup
python -m adintel online-...                     the shared online page: see .claude/skills/online-worker/SKILL.md"""
import argparse
import hashlib
import html
import json
import os
import sys
import time
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from . import brain, db, media
from .schema import Ad, Blocked

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("ADINTEL_DATA") or ROOT / "data").resolve()
MAX_ADS = 100


def domain_of(url):
    host = urlparse(url if "//" in url else "//" + url).hostname or ""
    return host.removeprefix("www.")


def open_db():
    DATA.mkdir(exist_ok=True)
    return db.connect(DATA / "ads.db")


def setup(ref):
    """ref is a client file (.json), or the domain of a client already in the database."""
    from .server import clean_domain
    con = open_db()
    if ref.endswith(".json"):
        cid = brain.import_client(con, json.loads(Path(ref).read_text(encoding="utf-8")), clean_domain)
    else:
        found = [r["id"] for r in con.execute("SELECT id,url FROM clients") if domain_of(r["url"]) == domain_of(ref)]
        if not found:
            sys.exit(f"No client {ref} in the database")
        cid = found[0]
    c = dict(con.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone())
    comps = [dict(r) for r in con.execute("SELECT * FROM competitors WHERE client_id=? AND status<>'removed' ORDER BY score DESC", (cid,))]
    return con, c, comps


class Lock:
    """One collection at a time on this computer, even if the app was restarted. Released when the process ends."""
    def __enter__(self):
        DATA.mkdir(exist_ok=True)
        self.f = open(DATA / "collect.lock", "a+")
        try:
            if sys.platform == "win32":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("فيه تجميع شغال دلوقتي")

    def __exit__(self, *a):
        self.f.close()


def note(con, run, platform, target, status, n, msg="", truncated=False, comp=None):
    con.execute("INSERT INTO run_sources(run_id,platform,target,status,ads,message,truncated,competitor_id) VALUES(?,?,?,?,?,?,?,?)",
                (run, platform, target, status, n, msg, truncated, comp))
    con.commit()


def collect(a):
    from .adapters import ADAPTERS
    from .browser import page
    con, client, comps = setup(a.client)
    comps = [c for c in comps if (a.all or c["status"] == "approved") and (not a.only or c["domain"] in a.only)]
    if not comps:
        sys.exit("مفيش منافسين معتمدين. اعتمدهم الأول")
    with Lock():
        run = db.new_run(con, client["id"], "collect")
        try:
            for platform, adapter in ADAPTERS.items():
                for i, t in enumerate(comps):
                    if i:
                        time.sleep(a.gap)
                    n, status, msg, stop = 0, "ok", "", False
                    try:
                        with page(a.headed) as pg:
                            for ad in adapter(pg, t, client["country"], a.max):
                                pk = db.save_ad(con, ad, run, client["id"], t["id"])
                                errs = media.save(con, DATA / "media", pk, ad)
                                n += 1
                                if errs:
                                    msg = f"media errors, last: {errs[-1]}"
                    except Blocked as e:
                        status, msg, stop = "blocked", str(e), True
                    except Exception as e:   # one target failing never stops the others
                        status, msg = "error", f"{type(e).__name__}: {str(e)[:200]}"
                    note(con, run, platform, t["name"], status, n, msg, n >= a.max, t["id"])
                    print(f"{platform:7} {t['name']:22} {status:8} ads={n} {msg}", flush=True)
                    if stop:
                        break
        finally:
            db.end_run(con, run)


def enrich(a):
    """Open the pages of Google ads that still lack a variation count: a few, slowly. One of each concept first."""
    from .adapters.google import detail
    from .browser import page
    con, client, _ = setup(a.client)
    rows = con.execute("""SELECT a.*, row_number() OVER (PARTITION BY ca.competitor_id, COALESCE(o.concept,a.headline,a.id) ORDER BY a.last_shown DESC) k
        FROM ads a JOIN client_ads c ON c.ad=a.id JOIN competitor_ads ca ON ca.ad=a.id LEFT JOIN opinions o ON o.ad=a.id AND o.client_id=c.client_id
        WHERE c.client_id=? AND a.platform='google' AND a.added_by='collector' AND a.variations IS NULL AND COALESCE(o.relevant,1)=1
        GROUP BY a.id ORDER BY k, a.last_shown DESC LIMIT ?""", (client["id"], a.max)).fetchall()
    if not rows:
        return print("nothing to enrich")
    with Lock():
        run, n, status, msg = db.new_run(con, client["id"], "enrich"), 0, "ok", ""
        with page(a.headed) as pg:
            for i, r in enumerate(rows):
                if i:
                    pg.wait_for_timeout(a.gap * 1000)
                ad = Ad("google", r["ad_id"], r["source_url"], format=r["format"], last_shown=r["last_shown"], raw=json.loads(r["raw"]))
                try:
                    detail(pg, ad)
                except Blocked as e:
                    status, msg = "blocked", str(e)
                    break
                except Exception as e:
                    status, msg = "error", f"{type(e).__name__}: {str(e)[:200]}"
                    continue
                if r["text_from"] == "image":   # keep the clean text that was read from the picture
                    ad.copy = ad.text_from = None
                media.save(con, DATA / "media", db.save_ad(con, ad, run, client["id"]), ad)
                n += 1
        note(con, run, "google", "enrich", status, n, msg)
        db.end_run(con, run)
    print(f"google enrich {status} ads={n} {msg}")


def read_site(a):
    from . import site
    from .browser import page
    from .server import clean_domain
    url = a.url if "//" in a.url else f"https://{a.url}"
    clean_domain(url)
    with page() as pg:
        site.block_trackers(pg)
        try:
            p = site.read(pg, url)
        except Blocked as e:
            sys.exit(f"blocked: {e}")
    if a.client:
        con, client, _ = setup(a.client)
        site.save(con, client["id"], url, p)
    print(json.dumps(p, ensure_ascii=False, indent=1))


def import_client(a):
    con, c, comps = setup(a.file)
    print(f"saved client {c['id']} {c['name']} with {len(comps)} competitors")


def tasks(a):
    """List the ads that need an opinion and draw them on numbered sheets, so many can be read in one look."""
    from .browser import page
    con, client, _ = setup(a.client)
    rows = con.execute("""SELECT a.id, a.platform, a.format, a.headline, a.copy, a.cta, a.landing_url, a.added_by, c.name competitor FROM ads a
        JOIN client_ads x ON x.ad=a.id LEFT JOIN competitor_ads ca ON ca.ad=a.id LEFT JOIN competitors c ON c.id=ca.competitor_id AND c.client_id=x.client_id
        WHERE x.client_id=? AND NOT EXISTS(SELECT 1 FROM opinions o WHERE o.ad=a.id AND o.client_id=x.client_id AND o.dna IS NOT NULL) GROUP BY a.id ORDER BY c.id, a.id""", (client["id"],)).fetchall()
    out, sheets = DATA / "sheets", []
    out.mkdir(exist_ok=True)
    if rows:
        with page() as pg:
            for k in range(0, len(rows), 12):
                cells = ""
                for r in rows[k:k + 12]:
                    m = con.execute("SELECT path FROM media WHERE ad=? AND kind<>'video' ORDER BY CASE kind WHEN 'upload' THEN 0 WHEN 'screenshot' THEN 1 WHEN 'preview' THEN 2 ELSE 3 END", (r["id"],)).fetchone()
                    img = f'<img src="{(DATA / "media" / m["path"]).as_uri()}">' if m else "no image"
                    cells += f'<div><b>{r["id"]} {html.escape(r["competitor"] or "-")}</b>{img}</div>'
                f = out / f"sheet{k // 12}"
                f.with_suffix(".html").write_text("<meta charset=utf-8><style>body{margin:0;display:grid;grid-template-columns:repeat(4,1fr);gap:6px;background:#999}"
                                                  "div{height:420px;background:#fff}b{display:block;background:#000;color:#ff0;font:18px sans-serif;height:28px}"
                                                  "img{width:100%;height:390px;object-fit:contain}</style>" + cells, encoding="utf-8")
                pg.set_viewport_size({"width": 1900, "height": 1280})
                pg.goto(f.with_suffix(".html").as_uri())
                pg.wait_for_timeout(300)
                pg.screenshot(path=str(f.with_suffix(".png")))
                f.with_suffix(".html").unlink()
                sheets.append(str(f.with_suffix(".png")))
    print(json.dumps({"client": client["name"], "profile": json.loads(client["profile"] or "null"), "ads": [dict(r) for r in rows], "sheets": sheets}, ensure_ascii=False, indent=1))


def import_analysis(a):
    con, client, _ = setup(a.client)
    try:
        n, m = brain.import_analysis(con, client["id"], json.loads(Path(a.file).read_text(encoding="utf-8")))
    except brain.Refused as e:
        sys.exit(f"refused, nothing saved: {e}")
    print(f"saved {n} opinions and {m} insights")


def add(a):
    from .server import add_manual, save_file
    con, client, comps = setup(a.client)
    comp = next((c["id"] for c in comps if c["domain"] == a.domain), None)
    if a.domain and not comp:
        sys.exit(f"{a.domain} is not a competitor of this client")
    img = Path(a.image).read_bytes() if a.image else None
    try:
        ad = add_manual(con, {"client": client["id"], "competitor": comp, "platform": a.platform, "url": a.url, "copy": a.copy,
                              "file": hashlib.sha256(img).hexdigest() if img else None})["id"]
        if img:
            save_file(con, ad, img)
    except ValueError as e:
        sys.exit(str(e))
    print("saved ad", ad)


def auto_job(a):
    from .auto import auto
    auto(a)


def report(a):
    import threading
    from http.server import ThreadingHTTPServer

    from .browser import page
    from .server import Handler
    con, client, _ = setup(a.client)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with page() as pg:
        pg.goto(f"http://127.0.0.1:{srv.server_port}/#/{client['id']}/report")
        pg.wait_for_selector(".report")
        pg.wait_for_load_state("networkidle")
        pg.pdf(path=a.out, format="A4", print_background=True, margin={k: "14mm" for k in ("top", "bottom", "left", "right")})
    srv.shutdown()
    print("saved", a.out)


def backup(a):
    """A consistent copy of the database plus every picture, in one zip."""
    import sqlite3
    con, tmp = open_db(), DATA / "backup.db"
    tmp.unlink(missing_ok=True)
    with sqlite3.connect(tmp) as dst:
        con.backup(dst)
    dst.close()
    out = ROOT / "backups" / f"adintel-{date.today().isoformat()}.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.write(tmp, "data/ads.db")
        for f in (DATA / "media").rglob("*.*"):
            z.write(f, f"data/media/{f.relative_to(DATA / 'media').as_posix()}")
    tmp.unlink()
    print("saved", out)


def show(a):
    con, client, _ = setup(a.client)
    for r in con.execute("""SELECT c.name, a.platform, count(*) n, sum(a.copy IS NOT NULL) t, sum(a.cta IS NOT NULL) b, sum(a.landing_url IS NOT NULL) l,
        sum(a.variations IS NOT NULL) v, sum(EXISTS(SELECT 1 FROM media m WHERE m.ad=a.id)) m, sum(EXISTS(SELECT 1 FROM opinions o WHERE o.ad=a.id AND o.client_id=x.client_id)) o,
        min(a.first_shown) f, max(a.last_shown) z FROM client_ads x JOIN ads a ON a.id=x.ad LEFT JOIN competitor_ads ca ON ca.ad=a.id
        LEFT JOIN competitors c ON c.id=ca.competitor_id AND c.client_id=x.client_id WHERE x.client_id=? GROUP BY 1,2""", (client["id"],)):
        print(f"{r['name'] or '-':22} {r['platform']:8} ads={r['n']} text={r['t']} cta={r['b']} landing={r['l']} variations={r['v']} media={r['m']} opinions={r['o']} {r['f']} -> {r['z']}")


def serve(a):
    from .server import run
    run(a.port, a.every_days, a.open)


def main():
    for s in (sys.stdout, sys.stderr):   # Windows consoles are not UTF-8 by default
        s.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="adintel", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(required=True)

    def cmd(name, fn, *pos):
        c = s.add_parser(name)
        for x in pos:
            c.add_argument(x)
        c.set_defaults(fn=fn)
        return c
    c = cmd("collect", collect, "client")
    c.add_argument("--only", nargs="+", help="competitor domains")
    c.add_argument("--all", action="store_true", help="include competitors that are not approved yet")
    c.add_argument("--max", type=int, default=MAX_ADS, help="most ads per competitor")
    c.add_argument("--gap", type=int, default=20, help="seconds between competitors")
    c.add_argument("--headed", action="store_true", help="show the browser window")
    e = cmd("enrich", enrich, "client")
    e.add_argument("--max", type=int, default=10, help="most ad pages to open in one go")
    e.add_argument("--gap", type=int, default=25, help="seconds between ad pages")
    e.add_argument("--headed", action="store_true")
    u = cmd("auto", auto_job, "client")
    u.add_argument("--only", choices=["analyze"])
    u.add_argument("--again", action="store_true", help="look for competitors again")
    cmd("read-site", read_site, "url").add_argument("--client", help="save the page under this client")
    cmd("import-client", import_client, "file")
    cmd("tasks", tasks, "client")
    cmd("import-analysis", import_analysis, "client", "file")
    m = cmd("add", add, "client")
    m.add_argument("--platform", default="meta")
    for o in ("--domain", "--url", "--image", "--copy"):
        m.add_argument(o)
    cmd("report", report, "client").add_argument("--out", default="report.pdf")
    cmd("show", show, "client")
    cmd("backup", backup)
    from . import online
    cmd("online-queue", online.queue, "file")
    cmd("online-apply", online.apply, "file", "id").add_argument("--pictures", nargs="*", default=[])
    cmd("online-approve", online.approve, "client")
    cmd("online-overrides", online.overrides, "file")
    cmd("online-pack", online.pack, "client", "out")
    cmd("online-site", online.site, "out")
    s.add_parser("online-restore").add_argument("files", nargs="+")
    s.choices["online-restore"].set_defaults(fn=online.restore)
    w = cmd("serve", serve)
    w.add_argument("--port", type=int, default=8765)
    w.add_argument("--every-days", type=int, default=0, help="collect again when the last collection is this old, while the app is open")
    w.add_argument("--open", action="store_true", help="open the browser")
    a = p.parse_args()
    a.fn(a)
