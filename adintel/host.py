"""The tool on a public host. Every result has its own folder and its own unguessable link, and one worker does the jobs in turn.
With DATABASE_URL (any free Postgres) results survive a restart of the host; without it they live until the host restarts."""
import base64
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from datetime import date
from pathlib import Path

from . import db, server
from .cli import DATA, ROOT, domain_of
from .online import WEB, shown, small

TOKEN = re.compile(r"^[\w-]{12,40}$")
JOBS_A_DAY, WAITING, LIMIT, KEPT = int(os.environ.get("JOBS_A_DAY") or 20), 8, 60 * 60, 150
MAX_FILE, MAX_ADDED = 8_000_000, 400
COMMANDS = {"/api/auto": "auto", "/api/collect": "collect", "/api/enrich": "enrich"}


class Store:
    """One row per result: a zip of its database and its pictures."""
    def __init__(self, url):
        self.url = url
        if url:
            with self.open() as c:
                c.execute("CREATE TABLE IF NOT EXISTS results(token text PRIMARY KEY, updated timestamptz DEFAULT now(), data bytea)")

    def open(self):
        import psycopg
        return psycopg.connect(self.url, connect_timeout=20)

    def save(self, token, data):
        if self.url:
            with self.open() as c:
                c.execute("INSERT INTO results(token,data) VALUES(%s,%s) ON CONFLICT(token) DO UPDATE SET data=excluded.data, updated=now()", (token, data))
                c.execute("DELETE FROM results WHERE token IN (SELECT token FROM results ORDER BY updated DESC OFFSET %s)", (KEPT,))   # stay inside the free space

    def load(self, token):
        if self.url:
            with self.open() as c:
                r = c.execute("SELECT data FROM results WHERE token=%s", (token,)).fetchone()
                return bytes(r[0]) if r else None


class Hub:
    def __init__(self, root=None, static=None, store=None):
        self.root, self.static = Path(root or DATA / "hosted"), Path(static or ROOT / "public/static/m")
        self.root.mkdir(parents=True, exist_ok=True)
        self.store = Store(os.environ.get("DATABASE_URL")) if store is None else store
        self.lock, self.wake = threading.RLock(), threading.Event()
        self.jobs, self.now, self.dirty, self.count = [], None, set(), (None, 0)
        threading.Thread(target=self.work, daemon=True).start()

    # ---------- results ----------
    def folder(self, token):
        if not TOKEN.match(str(token or "")):
            raise ValueError("اللينك مش مظبوط")
        d = self.root / token
        with self.lock:
            if not (d / "ads.db").is_file():
                data = self.store.load(token)
                if not data:
                    raise ValueError("النتيجة دي مش موجودة. ممكن تكون اتمسحت لما الاستضافة عملت إعادة تشغيل")
                self.unzip(d, data)
        return d

    def open(self, token):
        return db.connect(self.folder(token) / "ads.db")

    def unzip(self, d, data):
        tmp = d.with_name(d.name + ".new")
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(tmp)
        shutil.rmtree(d, ignore_errors=True)
        tmp.rename(d)

    def zip(self, token):
        d, out = self.folder(token), io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            src, mem = sqlite3.connect(d / "ads.db"), sqlite3.connect(":memory:")
            src.backup(mem)
            z.writestr("ads.db", mem.serialize())
            paths = [r[0] for r in mem.execute("SELECT DISTINCT path FROM media WHERE kind<>'video'")]
            src.close()
            mem.close()
            for p in paths:
                try:
                    z.writestr(f"media/{p}", small(d / "media" / p), zipfile.ZIP_STORED)
                except OSError:
                    pass
        return out.getvalue()

    def picture(self, token, path):
        """A small copy the page can load by address. The address holds the unguessable token."""
        name = f"{token}/{Path(path).stem}.webp"
        out = self.static / name
        if not out.is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(f".{secrets.token_hex(4)}")
            try:
                tmp.write_bytes(small(self.root / token / "media" / path))
            except OSError:
                return None
            tmp.replace(out)
        return name

    def data(self, token):
        con = self.open(token)
        try:
            d = server.client_data(con, con.execute("SELECT id FROM clients").fetchone()[0])
        finally:
            con.close()
        for ad in d["ads"]:
            ad["media"] = [m | {"path": p} for m in shown(ad["media"]) if (p := self.picture(token, m["path"]))]
        f = self.root / token
        with self.lock:
            place = next((i for i, j in enumerate(self.jobs) if j["token"] == token), None)
            live = bool(self.now and self.now["token"] == token)
        progress = None
        if live or place is None:
            try:
                progress = json.loads((f / "progress.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        if place is not None and not live:
            progress = {"steps": ["discover", "collect", "analyze", "count"], "step": None, "detail": "", "waiting": True}
        elif live and progress is None:
            progress = {"steps": [], "step": None, "detail": "", "waiting": False}
        why = f / "failure.txt"
        d.update(running=live or place is not None, progress=progress, failure=why.read_text(encoding="utf-8") if why.is_file() and not live and place is None else None)
        return d

    # ---------- jobs ----------
    def add(self, token, command, extra=()):
        with self.lock:
            if any(j["token"] == token for j in [*self.jobs, *([self.now] if self.now else [])]):
                raise ValueError("النتيجة دي شغالة فعلًا")
            if len(self.jobs) >= WAITING:
                raise ValueError("الدور مليان دلوقتي. جرب بعد ساعة")
            day, n = self.count
            n = n if day == date.today() else 0
            if n >= JOBS_A_DAY:
                raise ValueError("عدد التحليلات المجانية النهارده خلص. جرب بكرة")
            self.count = (date.today(), n + 1)
            (self.root / token / "failure.txt").unlink(missing_ok=True)
            self.jobs.append({"token": token, "command": command, "extra": list(extra)})
        self.wake.set()
        return {"ok": True}

    def work(self):
        while True:
            self.wake.wait(20)
            self.wake.clear()
            while True:
                with self.lock:
                    self.now = self.jobs.pop(0) if self.jobs else None
                if not self.now:
                    break
                token = self.now["token"]
                try:
                    self.run(**self.now)
                except Exception as e:   # one bad job never stops the worker
                    print("job", type(e).__name__, str(e)[:200], flush=True)
                self.dirty.add(token)
                with self.lock:
                    self.now = None
                self.flush()
            self.flush()

    def flush(self):
        for token in list(self.dirty):
            self.dirty.discard(token)
            try:
                self.store.save(token, self.zip(token))
            except Exception as e:
                print("save", type(e).__name__, str(e)[:200], flush=True)

    def run(self, token, command, extra):
        d = self.folder(token)
        con = db.connect(d / "ads.db")
        dom = domain_of(con.execute("SELECT url FROM clients").fetchone()[0])
        con.close()
        (d / "progress.json").unlink(missing_ok=True)
        log = d / "job.log"
        with open(log, "w") as out:
            p = subprocess.Popen([sys.executable, "-m", "adintel", command, dom, *extra], cwd=ROOT, stdout=out, stderr=out, env={**os.environ, "ADINTEL_DATA": str(d), "ADINTEL_HOSTED": "1"})
            try:
                code = p.wait(LIMIT)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                code = 1
        lines = [x for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        print(f"job {command} finished with {code}: {lines[-1][:200] if lines else ''}", flush=True)
        if code:
            (d / "failure.txt").write_text(lines[-1][:300] if lines else "وقف من غير سبب واضح", encoding="utf-8")

    # ---------- what the page can ask for ----------
    def start(self, body):
        token = secrets.token_urlsafe(15)
        d = self.root / token
        d.mkdir()
        con = db.connect(d / "ads.db")
        try:
            links = body.get("links") if isinstance(body.get("links"), list) else []
            server.start(con, {"url": str(body.get("url") or "")[:300], "country": body.get("country", "SA"), "links": [str(x)[:300] for x in links[:5]]})
        except Exception:
            con.close()
            shutil.rmtree(d, ignore_errors=True)
            raise
        con.close()
        self.dirty.add(token)
        return {"token": token}

    def brief(self, token):
        try:
            con = self.open(token)
        except ValueError:
            return None
        try:
            r = con.execute("SELECT name,url,(SELECT count(*) FROM client_ads) ads FROM clients").fetchone()
            return {"token": token, "name": r["name"], "url": r["url"], "ads": r["ads"], "archived": 0}
        finally:
            con.close()

    def change(self, token, fn, body):
        con = self.open(token)
        try:
            if fn in (server.add_manual, server.add_pasted) and con.execute("SELECT count(*) FROM ads WHERE added_by='person'").fetchone()[0] >= MAX_ADDED:
                raise ValueError(f"أقصى حاجة {MAX_ADDED} إعلان بإيدك لكل عميل")
            r = fn(con, {**body, "client": con.execute("SELECT id FROM clients").fetchone()[0]})
        finally:
            con.close()
        self.dirty.add(token)
        return r

    def upload(self, token, body):
        data = base64.b64decode(str(body.get("data") or ""), validate=True)
        if not 0 < len(data) <= MAX_FILE:
            raise ValueError("الصورة أكبر من 8 ميجا")
        try:
            from PIL import Image
            Image.open(io.BytesIO(data)).verify()
        except Exception:
            data = b"not a picture"   # save_file refuses it and removes the empty ad
        return self.change(token, lambda con, d: server.save_file(con, int(body["ad"]), data, self.root / token / "media"), {})

    def call(self, path, body, token):
        body = body if isinstance(body, dict) else {}
        if path == "/api/clients":
            return [c for t in (body.get("tokens") or [])[:60] if (c := self.brief(t))]
        if path == "/api/start":
            return self.start(body)
        if path == "/api/client":
            return self.data(token)
        if path in COMMANDS:
            con = self.open(token)
            ok = con.execute("SELECT 1 FROM competitors WHERE status='approved'").fetchone()
            con.close()
            if path != "/api/auto" and not ok:
                raise ValueError("اعتمد منافس واحد على الأقل الأول")
            return self.add(token, COMMANDS[path], ["--only", "analyze"] if path == "/api/auto" and body.get("only") == "analyze" else [])
        if path == "/api/file":
            return self.upload(token, body)
        fn = {"/api/competitor": server.set_competitor, "/api/manual": server.add_manual, "/api/paste": server.add_pasted}.get(path)
        if not fn:
            raise ValueError("طلب غير معروف")
        if path == "/api/paste":
            body["text"] = str(body.get("text") or "")[:400_000]
        return self.change(token, fn, body)

    def answer(self, q):
        try:
            return {"id": q["id"], "data": self.call(str(q.get("path")), q.get("body"), q.get("token"))}
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            return {"id": q.get("id"), "error": str(e)[:300] or "طلب غير معروف"}
        except Exception as e:
            print("call", type(e).__name__, str(e)[:200], flush=True)
            return {"id": q.get("id"), "error": "حصلت مشكلة. جرب تاني بعد شوية"}


def site(out):
    """The page's files in one folder, as the host serves them."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for f in ("app.js", "style.css", "icon.svg", "hosted/index.html", "hosted/hosted.js"):
        shutil.copy(WEB / f, out / Path(f).name)
    shutil.copytree(WEB / "fonts", out / "fonts", dirs_exist_ok=True)
    return out
