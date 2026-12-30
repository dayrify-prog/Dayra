"""A plain, logged-out Chromium. No stealth, no cookies carried over, no proxy rotation."""
import os
from contextlib import contextmanager

from playwright.sync_api import Error, sync_playwright


@contextmanager
def page(headed=False):
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(headless=not headed, executable_path=os.environ.get("ADINTEL_CHROMIUM") or None)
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
