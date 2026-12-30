"""Turn text a person copied from the Meta Ad Library page into ads. Works on the pasted text only; it opens nothing."""
import re
from datetime import date

from .schema import Ad

ID = re.compile(r"^[^\n\d]{3,40}[:：]\s*(\d{12,20})\s*$", re.M)   # "Library ID: 123" in any language
MONTHS = {m: i + 1 for i, names in enumerate((
    "jan يناير", "feb فبراير", "mar مارس", "apr أبريل ابريل", "may مايو", "jun يونيو", "jul يوليو", "aug أغسطس اغسطس",
    "sep سبتمبر", "oct أكتوبر اكتوبر", "nov نوفمبر", "dec ديسمبر")) for m in names.split()}
_M = r"([A-Za-z]{3,9}|[\u0621-\u064a]{4,7})"
DATE = re.compile(rf"(\d{{1,2}})\s+{_M}\.?,?\s+(\d{{4}})|{_M}\.?\s+(\d{{1,2}}),?\s+(\d{{4}})")
SPONSORED = re.compile(r"^(sponsored|م[ُ]?م[َ]?و[َّ]*ل|إعلان مُ?موَ?ّ?ل|برعاية)$", re.I)
NOISE = re.compile(r"^(platforms|المنصات|open drop-?down|see (ad|summary) details|فتح القائمة.*|(عرض|رؤية|الاطلاع على) تفاصيل.*|\d+:\d+( / \d+:\d+)?|\u200b)$", re.I)
CTA = {x.casefold() for x in ("Shop now", "Learn more", "Send message", "Send WhatsApp message", "WhatsApp", "Contact us", "Sign up", "Get quote", "Get offer", "Book now",
       "Order now", "Call now", "Apply now", "Download", "Subscribe", "Watch more", "Get directions", "Visit Instagram profile", "Visit profile", "Request time", "See menu", "Install now",
       "تسوق الآن", "تسوّق الآن", "معرفة المزيد", "اعرف المزيد", "إرسال رسالة", "إرسال رسالة واتساب", "واتساب", "اتصل بنا", "تسجيل الاشتراك", "الحصول على عرض", "احجز الآن",
       "اطلب الآن", "اتصل الآن", "التقديم الآن", "تنزيل", "اشتراك", "مشاهدة المزيد", "الحصول على الاتجاهات")}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _date(m):
    d, mon, y = (m[1], m[2], m[3]) if m[1] else (m[5], m[4], m[6])
    n = MONTHS.get(mon.lower()[:3]) or MONTHS.get(mon)
    try:
        return date(int(y), n, int(d)).isoformat() if n else None
    except ValueError:
        return None


def meta(text):
    text = re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", text).translate(DIGITS).replace("\r", "")
    hits, ads = list(ID.finditer(text)), {}
    for i, h in enumerate(hits):
        before = text[hits[i - 1].end() if i else 0:h.start()].strip().split("\n")[-1].strip().casefold()
        body = text[h.end():hits[i + 1].start() if i + 1 < len(hits) else len(text)]
        lines = [x.strip() for x in body.split("\n") if x.strip() and not NOISE.match(x.strip())]
        if i + 1 < len(hits) and lines and lines[-1].casefold() in ("active", "inactive", "نشط", "غير نشط"):
            lines.pop()
        ad = Ad("meta", h[1], f"https://www.facebook.com/ads/library/?id={h[1]}", added_by="person")
        ad.is_active = {"active": True, "نشط": True, "inactive": False, "غير نشط": False}.get(before)
        at = next((k for k, x in enumerate(lines) if SPONSORED.match(x)), None)
        head, rest = (lines[:at], lines[at + 1:]) if at is not None else (lines, [])
        for x in head:
            found = [d for m in DATE.finditer(x) if (d := _date(m))]
            if found and not ad.first_shown:
                ad.first_shown, ad.last_shown = found[0], found[1] if len(found) > 1 else None
            elif m := re.match(r"^(\d+)\s+(ads?|إعلان|إعلانات)\b", x):
                ad.variations = int(m[1])
        if at:
            ad.advertiser = head[-1]
        if rest:
            k = next((k for k in range(len(rest) - 1, -1, -1) if rest[k].casefold() in CTA), None)
            if k is not None:
                ad.cta = rest[k]
                rest = rest[:k]
            site = next((k for k, x in enumerate(rest) if re.fullmatch(r"(www\.)?[\w-]+(\.[\w-]+)+(/\S*)?", x, re.A | re.I)), None)
            if site is not None:   # the ad's link box: site, title, description
                ad.headline = rest[site + 1] if site + 1 < len(rest) else None
                rest = rest[:site]
            ad.copy = "\n".join(rest)[:4000] or None
            ad.text_from = "person" if ad.copy else None
        ads[h[1]] = ad
    return list(ads.values())
