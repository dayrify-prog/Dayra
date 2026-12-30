"""A plain, logged-out Chromium. No stealth, no cookies carried over, no proxy rotation."""
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager

from playwright.sync_api import Error, sync_playwright


@contextmanager
def page(headed=False):
    with sync_playwright() as p:
        # web pages are written by strangers: the browser does not get the keys this process holds
        env = {k: v for k, v in os.environ.items() if not k.endswith(("_KEY", "_URL", "_TOKEN"))}
        start = lambda path=None: p.chromium.launch(headless=not headed, executable_path=path, env=env, args=["--disable-dev-shm-usage"])
        try:
            path = os.environ.get("ADINTEL_CHROMIUM")
            try:
                b = start(path)
            except Error:   # a public host: use the system's browser, or fetch the pinned one once
                if path or not os.environ.get("ADINTEL_HOSTED"):
                    raise
                try:
                    b = start(shutil.which("chromium") or "missing")
                except Error:
                    subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=False, timeout=600)
                    b = start()
        except Error as e:   # nothing can work without a browser: stop the whole job and say why
            raise SystemExit(f"المتصفح ماشتغلش. اقفل الأداة وشغّل ملف start تاني عشان يتثبت (playwright: {str(e).splitlines()[0][:120]})")
        try:
            # keep scale 1: at 2, Chromium crops the sandboxed ad frames in screenshots
            yield b.new_page(locale="ar-SA", viewport={"width": 1280, "height": 1300})
        finally:
            b.close()


def goto(pg, url, tries=3):
    """Retry dropped connections only. A refusal from the site is never retried."""
    for i in range(tries):
        try:
            return pg.goto(url, timeout=25000, wait_until="domcontentloaded")
        except Error as e:
            if i == tries - 1 or not any(x in str(e) for x in ("ERR_TUNNEL", "ERR_CONNECTION", "ERR_NETWORK", "Timeout")):
                raise
            pg.wait_for_timeout(3000 * (i + 1))
