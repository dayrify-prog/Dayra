"""Google Ads Transparency Center, read from what the public page itself loads."""
import json
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Error

from ..browser import goto
from ..schema import Ad, Blocked

BASE = "https://adstransparency.google.com"
FORMATS = {1: "text", 2: "image", 3: "video"}
YT = re.compile(r"(?:ytimg\.com/vi(?:_webp)?/|youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=)|youtu\.be/)([\w-]{11})")


def _date(ts):
    return datetime.fromtimestamp(int(ts["1"]), timezone.utc).date().isoformat() if ts else None


def landing_from(hrefs):
    """Read the target written inside the ad link. Never open the link: a click would charge the advertiser."""
    for h in hrefs:
        u = urlparse(h)
        if "googleadservices" in u.netloc or "doubleclick" in u.netloc:
            t = parse_qs(u.query).get("adurl", [""])[0]
            if t.startswith("http"):
                return t
        elif u.scheme in ("http", "https") and not re.search(r"(^|\.)(google|gstatic|youtube|googlesyndication)\.", u.netloc):
            return h
    return None


def _check(pg, status=200):
    if "/sorry/" in pg.url or status in (403, 429):
        raise Blocked(f"Google refused ({status}) {pg.url[:80]}")


def _read_box(ad, box):
    """Fill copy, landing page, media and a rendering from one drawn ad."""
    texts, hrefs, html = [], [], box.evaluate("e => e.outerHTML")
    ad.media_urls += re.findall(r"https://tpc\.googlesyndication\.com/(?:archive/)?simgad/\d+", html)
    for fe in box.locator("iframe").all():
        queue = [fe.element_handle().content_frame()]
        while queue:
            f = queue.pop(0)
            if not f:
                continue
            queue += f.child_frames
            try:
                texts.append(f.evaluate("() => document.body ? document.body.innerText : ''"))
                hrefs += f.evaluate("() => [...document.querySelectorAll('a[href]')].map(a => a.href)")
                ad.media_urls += f.evaluate("() => [...document.images].filter(i => i.naturalWidth >= 150 && i.naturalHeight >= 100 && i.src.startsWith('https')).map(i => i.src)")
                html += f.url + f.evaluate("() => document.documentElement.outerHTML")
            except Error:
                pass
    ad.copy = "\n".join(t.strip() for t in texts if t.strip())[:4000] or None
    ad.text_from = "source" if ad.copy else None
    ad.landing_url = landing_from(hrefs)
    if ad.format == "video" and (m := YT.search(html)):
        ad.video_url = f"https://www.youtube.com/watch?v={m[1]}"
        ad.media_urls.append(f"https://i.ytimg.com/vi/{m[1]}/hqdefault.jpg")
    try:
        ad.screenshot = box.screenshot(timeout=8000)
    except Error:
        pass


def detail(pg, ad):
    """Open one ad's own page: number of variations and a full rendering. Costs one page load per ad."""
    got = {}

    def on_resp(r):
        if "GetCreativeById" in r.url and r.status == 200:
            try:
                got.update(json.loads(r.text()).get("1", {}))
            except (Error, ValueError):
                pass
    pg.on("response", on_resp)
    try:
        r = goto(pg, ad.source_url)
        _check(pg, r.status if r else 200)
        pg.wait_for_timeout(6000)
    finally:
        pg.remove_listener("response", on_resp)
    if got.get("2") == ad.ad_id:
        ad.variations = len(got.get("5", [])) or None
    box = pg.locator("creative:visible").first
    if box.count():
        _read_box(ad, box)


def collect(pg, target, country, limit):
    """Everything from one results page, so a competitor costs one page load."""
    rows, state = {}, {"seen": False, "refused": None}

    def on_resp(r):
        if "SearchCreatives" not in r.url:
            return
        if r.status != 200:
            state["refused"] = r.status
            return
        try:
            data = json.loads(r.text())
        except (Error, ValueError):
            return
        state["seen"] = True
        for x in data.get("1", []):
            rows.setdefault(x["2"], x)
    pg.on("response", on_resp)
    try:
        r = goto(pg, f"{BASE}/?region={country}&domain={target['domain']}")
        _check(pg, r.status if r else 200)
        pg.wait_for_timeout(7000)
        if state["refused"]:
            raise Blocked(f"Google refused the result list ({state['refused']})")
        if not state["seen"]:
            raise RuntimeError("Google page loaded but returned no result list")
        done = set()
        while len(done) < min(limit, len(rows)):
            before = len(done)
            for card in pg.locator("creative-preview").all():
                href = card.locator("a[href*='/creative/']").first.get_attribute("href", timeout=3000) or ""
                m = re.search(r"/creative/(CR\d+)", href)
                if not m or m[1] in done or m[1] not in rows or len(done) >= limit:
                    continue
                x = rows[m[1]]
                ad = Ad("google", x["2"], f"{BASE}/advertiser/{x['1']}/creative/{x['2']}?region={country}",
                        advertiser=x.get("12"), advertiser_id=x["1"], format=FORMATS.get(x.get("4")),
                        first_shown=_date(x.get("6")), last_shown=_date(x.get("7")), raw=x, partial=True,
                        shown_days=x.get("13"))   # field 13 is undocumented; it behaves like a count of days shown
                try:
                    card.scroll_into_view_if_needed(timeout=5000)
                    pg.wait_for_timeout(900)
                    _read_box(ad, card.locator("creative").first)
                except Error as e:
                    ad.raw["render_error"] = str(e)[:200]
                done.add(x["2"])
                yield ad
            if len(done) == before:   # nothing new on screen: open the full list once, then scroll
                more = pg.get_by_text(re.compile("See all ads|عرض جميع الإعلانات|عرض كل الإعلانات")).first
                if more.count() and more.is_visible():
                    more.click()
                pg.mouse.wheel(0, 20000)
                pg.wait_for_timeout(5000)
                if not any((re.search(r"CR\d+", c.get_attribute("href") or "") or [""])[0] not in done
                           for c in pg.locator("creative-preview a[href*='/creative/']").all()):
                    break
    finally:
        pg.remove_listener("response", on_resp)
