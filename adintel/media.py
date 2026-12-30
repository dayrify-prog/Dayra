import hashlib
from pathlib import Path
from urllib.request import Request, urlopen

from .db import now

EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif", "video/mp4": "mp4"}
MAX_BYTES = 80_000_000


def _store(con, root, ad_pk, data, ext, kind, url):
    sha = hashlib.sha256(data).hexdigest()
    path = Path(root) / sha[:2] / f"{sha}.{ext}"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)
    con.execute("INSERT OR IGNORE INTO media(ad,kind,path,sha256,source_url,saved_at) VALUES(?,?,?,?,?,?)",
                (ad_pk, kind, path.relative_to(root).as_posix(), sha, url, now()))
    con.commit()


def save(con, root, ad_pk, ad):
    """Save the rendering and every file. Returns the errors, so a bad file never loses the ad."""
    errors = []
    if ad.screenshot:
        # keep one rendering of each kind per ad; screenshots differ by a few pixels between runs
        kind = "preview" if ad.partial else "screenshot"
        if not con.execute("SELECT 1 FROM media WHERE ad=? AND kind=?", (ad_pk, kind)).fetchone():
            _store(con, root, ad_pk, ad.screenshot, "png", kind, ad.source_url)
    for url in dict.fromkeys(ad.media_urls):
        if con.execute("SELECT 1 FROM media WHERE ad=? AND source_url=?", (ad_pk, url)).fetchone():
            continue
        try:
            with urlopen(Request(url, headers={"User-Agent": "adintel/0.1"}), timeout=30) as r:
                ext = EXT.get(r.headers.get_content_type())
                data = r.read(MAX_BYTES + 1)
            if not ext or len(data) > MAX_BYTES:
                raise ValueError("not a supported media file, or too large")
            _store(con, root, ad_pk, data, ext, "video" if ext == "mp4" else "image", url)
        except Exception as e:
            errors.append(f"{url[:80]}: {e}")
    return errors
