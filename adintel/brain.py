"""Rules for what Claude Code may save: scores, opinions and insights. Anything without real ads behind it is refused."""
import json
import re

from . import db

WEIGHTS = {"similarity": 35, "price": 20, "location": 20, "audience": 15, "advertising": 10}
TYPES = {"direct", "indirect", "premium", "budget", "leader", "alternative", "added"}
DESTINATIONS = {"website", "product", "whatsapp", "call", "form", "booking", "map", "message", "app", "unknown"}
KINDS = {"dna", "pattern", "everyone", "nobody", "gap", "risk", "test"}
# The creative DNA: the same short list for every ad, so ads and competitors can be counted and compared
DNA = {"hook": {"question", "offer", "price", "claim", "proof", "problem", "product", "brand", "none"},
       "visual": {"product", "project", "texture", "person", "before_after", "demo", "graphic", "catalog", "map", "text_only", "missing"},
       "feeling": {"luxury", "trust", "urgency", "saving", "nature", "practical", "joy", "fear", "status", "neutral"},
       "proof": {"none", "rating", "warranty", "number", "certificate", "demo", "award", "testimonial", "known_project"},
       "language": {"ar", "en", "both", "other", "none"}, "text": {"low", "medium", "high"}}
OPINION = ("concept", "hook", "angle", "offer", "audience", "destination", "why", "weakness", "beat")
CLAIMS = re.compile(r"\b(ROAS|CPA|CTR|ROI)\b|معدل التحويل|مضمون النجاح|بيحقق مبيعات|بيكسب", re.I)
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


class Refused(ValueError):
    pass


def score(parts):
    """0-100 over the parts we know. An unknown part is left out, never guessed."""
    for k, v in parts.items():
        if k not in WEIGHTS or (v is not None and not 0 <= v <= WEIGHTS[k]):
            raise Refused(f"score part {k}={v} is outside 0-{WEIGHTS.get(k)}")
    known = {k: v for k, v in parts.items() if v is not None}
    return int(sum(known.values()) / sum(WEIGHTS[k] for k in known) * 100 + .5) if known else None


def import_client(con, cfg, clean_domain):
    """Save a client profile and its competitors. Each competitor needs a reason and a proof link."""
    client = {**cfg["client"], "url": f"https://{clean_domain(cfg['client']['url'])}/"}
    comps = []
    for c in cfg["competitors"]:
        if c.get("type") not in TYPES:
            raise Refused(f"{c['name']}: unknown type {c.get('type')}")
        if not c.get("reason") or not any(str(u).startswith("http") for u in c.get("evidence", [])):
            raise Refused(f"{c['name']}: a reason and a proof link are required")
        comps.append({**c, "domain": clean_domain(c["domain"]), "score": score(c.get("parts") or {})})
    if clean_domain(client["url"]) in [c["domain"] for c in comps]:
        raise Refused("the client cannot be its own competitor")
    cid = db.upsert_client(con, client, cfg.get("search_phrases"))
    for c in comps:
        db.upsert_competitor(con, cid, c)
    con.commit()
    return cid


def _numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", str(text or "").translate(DIGITS)))


def _dna(d, what):
    if not isinstance(d, dict):
        raise Refused(f"{what}: dna is required")
    for k, allowed in DNA.items():
        if d.get(k) not in allowed:
            raise Refused(f"{what}: dna.{k}={d.get(k)} is not one of {sorted(allowed)}")
    return json.dumps({k: d[k] for k in DNA} | {"colors": [str(c)[:20] for c in d.get("colors", [])][:3]}, ensure_ascii=False)


# what can be read off a screenshot that a person added
SEEN = ("advertiser", "format", "landing_url", "first_shown", "last_shown", "is_active", "variations", "likes", "ctr_rank", "budget_level")


def _seen_on_screenshot(con, i, r):
    if not con.execute("SELECT 1 FROM ads WHERE id=? AND added_by='person'", (i,)).fetchone():
        return
    for k in SEEN:
        if r.get(k) is not None:
            con.execute(f"UPDATE ads SET {k}=COALESCE({k},?) WHERE id=?", (r[k], i))


def import_analysis(con, cid, data):
    """All or nothing: one ungrounded line refuses the whole file."""
    own = {r["id"]: dict(r) for r in con.execute("SELECT a.* FROM ads a JOIN client_ads c ON c.ad=a.id WHERE c.client_id=?", (cid,))}

    def ids(x, what):
        if not x.get("ads") or not set(x["ads"]) <= own.keys():
            raise Refused(f"{what}: must point to real ads of this client, got {x.get('ads')}")
        return x["ads"]

    def conf(x, what):
        if not isinstance(x.get("confidence"), (int, float)) or not .3 <= x["confidence"] <= .9:
            raise Refused(f"{what}: confidence must be 0.3-0.9")
        return x["confidence"]
    t, seen = db.now(), {}
    try:
        for r in data.get("readings", []):   # text copied from the picture: a fact, marked as read from the image
            for i in ids(r, "reading"):
                con.execute("UPDATE ads SET headline=COALESCE(?,headline), cta=COALESCE(?,cta), text_from=CASE WHEN copy IS NULL AND ? IS NOT NULL THEN 'image' ELSE text_from END, "
                            "copy=COALESCE(copy,?) WHERE id=?", (r.get("headline"), r.get("cta"), r.get("copy"), r.get("copy"), i))
                _seen_on_screenshot(con, i, r)
        for o in data.get("opinions", []):
            what = f"opinion on {o.get('ads')}"
            missing = [k for k in OPINION if not str(o.get(k) or "").strip()]
            if missing:
                raise Refused(f"{what}: missing {missing}")
            if o["destination"] not in DESTINATIONS:
                raise Refused(f"{what}: unknown destination {o['destination']}")
            if m := CLAIMS.search(" ".join(str(o[k]) for k in OPINION)):
                raise Refused(f"{what}: performance claim without a source: {m[0]}")
            for i in ids(o, what):
                a = con.execute("SELECT headline,copy FROM ads WHERE id=?", (i,)).fetchone()
                dna = _dna(o.get("dna"), what)
                extra = _numbers(o["offer"]) - _numbers(f"{a['headline']} {a['copy']}")
                if extra:
                    raise Refused(f"{what}: offer mentions {extra}, which is not in the text of ad {i}")
                seen[i] = bool(o.get("relevant", True))
                con.execute(f"INSERT OR REPLACE INTO opinions(client_id,ad,relevant,{','.join(OPINION)},confidence,made_at,dna) VALUES({','.join('?' * (len(OPINION) + 6))})",
                            (cid, i, seen[i], *(o[k] for k in OPINION), conf(o, what), t, dna))
        relevant = {r["ad"] for r in con.execute("SELECT ad FROM opinions WHERE client_id=? AND relevant=1", (cid,))}
        if data.get("insights"):
            con.execute("DELETE FROM insights WHERE client_id=?", (cid,))
        for n in data.get("insights", []):
            what = f"insight {n.get('title')}"
            if n.get("kind") not in KINDS or not n.get("title") or not n.get("body"):
                raise Refused(f"{what}: kind, title and body are required")
            if CLAIMS.search(n["title"] + n["body"]):
                raise Refused(f"{what}: performance claim without a source")
            if not set(ids(n, what)) <= relevant:
                raise Refused(f"{what}: uses ads marked as outside the client's field: {set(n['ads']) - relevant}")
            con.execute("INSERT INTO insights(client_id,kind,title,body,competitor,ads,confidence,made_at) VALUES(?,?,?,?,?,?,?,?)",
                        (cid, n["kind"], n["title"], n["body"], n.get("competitor"), json.dumps(n["ads"]), conf(n, what), t))
    except Exception:
        con.rollback()
        raise
    con.commit()
    return len(seen), len(data.get("insights", []))


def signal(days, variations, repeats):
    """How strongly an ad looks kept on purpose, out of 100. Not a proof of sales. Unknown parts are left out of the total."""
    parts = [("days", min(days, 365) / 365 * 50, 50)] if days else []
    if variations:
        parts.append(("variations", min(variations, 10) / 10 * 25, 25))
    if repeats:
        parts.append(("repeats", min(repeats - 1, 5) / 5 * 25, 25))
    if not days:
        return None
    return {"score": round(sum(p[1] for p in parts) / sum(p[2] for p in parts) * 100),
            "parts": {k: [round(v, 1), m] for k, v, m in parts}}
