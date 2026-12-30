"""Read a public web page and note how it sells. Used for the client, for competitors and for landing pages."""
import ipaddress
import json
import re
import socket
from functools import lru_cache
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from . import db
from .browser import goto
from .schema import Blocked

TRACKERS = re.compile(r"google-analytics|googletagmanager|doubleclick|facebook\.(com|net)|hotjar|clarity\.ms|snapchat|sc-static|tiktok|/api/track|/collect\b")
PRICE = re.compile(r"(?<![\d.,])[1-9][\d,]*(?:\.\d+)?[ \xa0]*(?:ر\.?\s?س|ريال|SAR|SR\b|⃁)|(?:\bSAR|\bSR|⃁)[ \xa0]*[1-9][\d,]*(?:\.\d+)?")

SCAN = """() => { const h = [...document.querySelectorAll('a[href]')].map(a => a.href), t = document.body ? document.body.innerText : '';
 const forms = [...document.forms].filter(f => f.querySelector('textarea,input[type=email],input[type=tel]')).length;
 return { title: document.title, text: t, hrefs: h, forms, description: document.querySelector('meta[name=description]')?.content || '',
 headings: [...document.querySelectorAll('h1,h2,h3')].map(e => e.innerText.trim()).filter(Boolean).slice(0, 40),
 buttons: [...document.querySelectorAll('button,[role=button]')].map(e => e.innerText.trim()).filter(Boolean).slice(0, 60),
 ld: [...document.querySelectorAll('script[type="application/ld+json"]')].map(e => e.textContent).join(' ').slice(0, 20000) } }"""


@lru_cache(4096)
def public(host):
    """False for a name that points inside this machine or its network, so a link can never be used to look there."""
    try:
        return all(ipaddress.ip_address(x[4][0].split("%")[0]).is_global for x in socket.getaddrinfo(host, None))
    except (OSError, ValueError, UnicodeError):
        return bool(re.search(r"\.[a-z][a-z0-9-]+$", host or ""))   # not resolved here (a proxy does it): only real domain names


def allowed(url):
    """Respect robots.txt. A site without one allows reading."""
    u = urlparse(url)
    try:
        with urlopen(Request(f"{u.scheme}://{u.netloc}/robots.txt", headers={"User-Agent": "adintel/0.2"}), timeout=10) as r:
            rp = RobotFileParser()
            rp.parse(r.read(200_000).decode("utf-8", "replace").splitlines())
            return rp.can_fetch("*", url)
    except Exception:
        return True


def signals(d):
    """Facts found on the page. business is a guess from those facts and is labelled as one."""
    h, words = " ".join(d["hrefs"]).lower(), " ".join([d["text"], *d["buttons"]]).lower()
    s = {"whatsapp": bool(re.search(r"wa\.me|whatsapp", h)), "call": "tel:" in h, "form": d["forms"] > 0,
         "cart": bool(re.search(r"/cart|/checkout|add-to-cart", h) or re.search(r"أضف (إلى|للـ?) ?(ال)?سلة|add to cart", words)),
         "booking": bool(re.search(r"calendly|/booking|/appointment", h) or "احجز" in words),
         "message": bool(re.search(r"m\.me/|ig\.me/", h)), "map": bool(re.search(r"google\.[a-z.]+/maps|maps\.app\.goo|goo\.gl/maps", h)),
         "prices": list(dict.fromkeys(m.group(0).strip() for m in PRICE.finditer(d["text"])))[:12],
         "social": sorted({x.split("?")[0] for x in d["hrefs"] if re.search(r"(instagram|tiktok|snapchat|linkedin|facebook|x|twitter)\.com/[\w.@/-]+", x)})[:10]}
    s["business_guess"] = "ecommerce" if s["cart"] else "leads" if s["form"] or s["whatsapp"] or s["call"] else "unknown"
    return s


def read(pg, url):
    if not public(urlparse(url).hostname or ""):
        raise Blocked(f"{url} is not a public address")
    if not allowed(url):
        raise Blocked(f"robots.txt does not allow {url}")
    r = goto(pg, url, tries=2)
    if r and r.status >= 400:
        raise Blocked(f"HTTP {r.status} from {url}")
    pg.wait_for_timeout(2500)
    if not pg.url.startswith("http"):   # the page moved to an address we could not open
        raise Blocked(f"{url} did not open")
    d = pg.evaluate(SCAN)
    return {"url": pg.url, "title": d["title"], "description": d["description"], "headings": d["headings"],
            "signals": signals(d), "text": d["text"][:12000],
            "links": list(dict.fromkeys(x for x in d["hrefs"] if urlparse(x).netloc == urlparse(pg.url).netloc))[:60]}


def block_trackers(pg):
    pg.route("**/*", lambda route: route.abort() if not public(urlparse(route.request.url).hostname or "") or TRACKERS.search(route.request.url) or route.request.resource_type in ("media", "font", "image") else route.continue_())


def save(con, cid, asked, p):
    con.execute("INSERT OR REPLACE INTO pages VALUES(?,?,?,?,?,?,?)", (cid, asked, (urlparse(asked).hostname or "").removeprefix("www."),
                p["title"], json.dumps(p["signals"], ensure_ascii=False), p["text"], db.now()))
    con.commit()
