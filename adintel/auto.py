"""The whole job from a website link: understand the client, find competitors, collect, analyze.
The thinking is done by the Claude Code already installed on this computer, or by a free Gemini key when GEMINI_API_KEY is set."""
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from . import db, free
from .cli import DATA, ROOT, collect, domain_of, enrich, setup

STEPS = ["discover", "collect", "analyze", "count"]
LIMIT = 45 * 60
# Pages and ads are written by strangers, so Claude gets these commands and folders only, never a free shell.
COMMANDS = ["read-site", "import-client", "import-analysis", "tasks", "show"]
ALLOWED = ["WebSearch", "Read", "Glob", "Grep", "Edit(/clients/**)", "Edit(/data/**)", *(f"Bash(python -m adintel {c} *)" for c in COMMANDS)]


class Progress:
    def __init__(self, cid, steps):
        self.d = {"client": cid, "steps": steps, "step": None, "detail": "", "finished": False}

    def set(self, **k):
        self.d.update(k, at=db.now())
        tmp = DATA / "progress.tmp"
        tmp.write_text(json.dumps(self.d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(DATA / "progress.json")


def describe(tool, x):
    """One plain line for what Claude is doing right now."""
    if tool == "WebSearch":
        return f"بيدور على: {x.get('query', '')}"
    c = x.get("command", "")
    if "read-site" in c:
        return "بيقرا " + next((domain_of(w.strip("'\"")) for w in c.split() if "." in w and "adintel" not in w), "موقع")
    if "import-client" in c:
        return "بيحفظ المنافسين"
    if "import-analysis" in c:
        return "بيراجع التحليل ويحفظه"
    if "tasks" in c or tool == "Read":
        return "بيبص على صور الإعلانات" if "tasks" in c or ".png" in x.get("file_path", "") else "بيراجع الملفات"
    if tool in ("Write", "Edit"):
        return "بيكتب النتيجة"


def ask_claude(prompt, progress):
    exe = shutil.which("claude")
    if not exe:
        sys.exit("محتاج Claude Code على الجهاز ده. ثبته من https://claude.com/claude-code وسجل دخولك مرة واحدة، وبعدها دوس الزرار تاني")
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}   # never bill an API key
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    p = subprocess.Popen([exe, "-p", "--output-format", "stream-json", "--verbose", "--strict-mcp-config", "--setting-sources", "project",
                          "--permission-mode", "default", "--tools", "Bash,Read,Write,Edit,Glob,Grep,WebSearch", "--allowedTools", *ALLOWED],
                         cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    timer = threading.Timer(LIMIT, p.kill)
    timer.start()
    last, result = "", None
    try:
        p.stdin.write(prompt)
        p.stdin.close()
        for line in p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                last = line.strip() or last
                continue
            if m.get("type") == "result":
                result = m
            for b in (m.get("message") or {}).get("content") or [] if m.get("type") == "assistant" else []:
                if b.get("type") == "tool_use" and (text := describe(b["name"], b.get("input") or {})):
                    progress.set(detail=text)
        p.wait()
    finally:
        timer.cancel()
        if p.poll() is None:
            p.kill()
    if not result or result.get("is_error"):
        why = str((result or {}).get("result") or last or "وقف من غير سبب")[:220]
        sys.exit(f"Claude ماكملش: {why}")
    print(str(result.get("result", ""))[:1500], flush=True)


def prompt(part, dom):
    skill = (ROOT / ".claude/skills/analyze-client/SKILL.md").read_text(encoding="utf-8")
    return (f"{skill}\n\n---\nYou were started by a button in the app. Nobody can answer questions: decide and go on. Client: {dom}\n"
            f"Do only part {part}. Run every command as `python -m adintel ...` from the current folder, one command per call, with no pipes or redirects. "
            "Write files with the Write tool, inside clients/ or data/ only.")


def auto(a):
    con, client, comps = setup(a.client)
    dom, cid = domain_of(client["url"]), client["id"]
    steps = ["analyze"] if a.only == "analyze" else STEPS
    pr = Progress(cid, steps)
    # competitors the person typed carry no reason; Claude still looks for the rest
    known = client["profile"] and any(c["reason"] for c in comps)
    if "discover" in steps:
        pr.set(step="discover", detail="بيفتح موقع العميل")
        if not known or a.again:
            try:
                free.discover(dom, pr) if free.available() else ask_claude(prompt("A, steps 1 to 6 (leave out step 7)", dom), pr)
            except free.OutOfQuota:
                sys.exit("حصة الـ AI المجانية خلصت النهارده. دوس كمّل بكرة")
            con, client, comps = setup(dom)
            if not any(c["reason"] for c in comps):
                sys.exit("مالقيناش منافسين بدليل كفاية. جرب تاني أو ضيف منافس بإيدك")
        con.execute("UPDATE competitors SET status='approved' WHERE client_id=? AND status='proposed'", (cid,))
        con.commit()
        pr.set(step="collect", detail="بيجمع إعلانات Google لكل منافس")
        # after a refusal the next try goes on with the competitors that were not reached
        rest = [r["domain"] for r in con.execute("""SELECT domain FROM competitors c WHERE client_id=? AND status='approved' AND NOT EXISTS(SELECT 1 FROM run_sources s
            JOIN runs r ON r.id=s.run_id WHERE s.competitor_id=c.id AND s.status='ok' AND r.started_at>?)""", (cid, (datetime.now(timezone.utc) - timedelta(hours=20)).isoformat()))]
        if rest:
            collect(SimpleNamespace(client=dom, all=False, only=rest, max=100, gap=20, headed=False))
    last = con.execute("SELECT max(id) FROM runs WHERE client_id=? AND kind='collect'", (cid,)).fetchone()[0]
    refused = "discover" in steps and rest and con.execute("SELECT 1 FROM run_sources WHERE run_id=? AND status='blocked'", (last,)).fetchone()
    left = con.execute("""SELECT count(*) FROM client_ads x WHERE x.client_id=? AND NOT EXISTS(SELECT 1 FROM opinions o WHERE o.ad=x.ad AND o.client_id=x.client_id
        AND o.dna IS NOT NULL)""", (cid,)).fetchone()[0]
    if left:
        pr.set(step="analyze", detail=f"قدامه {left} إعلان")
        free.analyze(dom, pr) if free.available() else ask_claude(prompt("B", dom), pr)
        if not con.execute("SELECT 1 FROM insights WHERE client_id=?", (cid,)).fetchone():
            sys.exit("التحليل ماتحفظش. دوس حلل الإعلانات تاني")
    if refused:
        sys.exit("Google وقف الطلبات من السيرفر مؤقتًا قبل ما نخلص كل المنافسين. اللي اتجمع محفوظ. استنى ساعتين على الأقل ودوس كمّل")
    if "count" in steps:
        pr.set(step="count", detail="بيعد نسخ الإعلانات على مهله")
        enrich(SimpleNamespace(client=dom, max=8, gap=25, headed=False))
    pr.set(step=None, detail="", finished=True)
