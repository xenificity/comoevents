#!/usr/bin/env python3
"""CoMo Events feed builder.

Pulls public event listings for Columbia, Missouri from several sources,
normalizes them, geocodes venues, de-duplicates, and writes events.json.

Sources (all public, no login):
  mizzou        calendar.missouri.edu  (LiveWhale JSON + RSS with coordinates)
  engage        engage.missouri.edu    (MU Engage / CampusGroups .ics: student-org events with a public location)
  visitcolumbia visitcolumbiamo.com    (WordPress REST + event page for address)
  eventbrite    eventbrite.com         (listing page server data)
  allevents     allevents.in           (listing JSON-LD; mirrors public Facebook events)
  baselocal     baselocal.com          (listing JSON-LD)
  bluenote      thebluenote.com / rosemusichall.com (calendar cards + event pages)
  dbrl          events.dbrl.org        (Communico JSON)
  pierpont      pierpontstore.com      (events list in the site's pierpont-data.js)

Usage:  python3 aggregate.py [--out events.json] [--max-geocode 80] [--days 90]
"""
import argparse, datetime as dt, hashlib, html, json, os, re, sys, time
from zoneinfo import ZoneInfo
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
TZ = ZoneInfo("America/Chicago")
UA = "CoMoEvents/1.0 (+https://comoevent.com)"   # identifies us to OpenStreetMap; no personal address in public code
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130 Safari/537.36")
DOWNTOWN = (38.9517, -92.3341)   # 9th & Broadway
RADIUS_KM = 25.0
HORIZON_DAYS = 60            # drop events starting more than ~2 months out
KEEP_ENDED_DAYS = 2          # an event leaves the feed (and its page and cover go) 2 days after it ends
# Seasonal stars: in season, events with this strong concept tag get an emoji on their map pin
# ("badge") and a popularity boost so they rank near the top. Add rows for other holidays.
FEATURED = [dict(tag="halloween", emoji="🎃", start=(10, 1), end=(11, 2), boost=25)]
FAR_OK_SOURCES = {"lyceum"}   # regional venues the user asked to include despite the distance
# Towns outside the map area. An event whose venue or address names one is dropped even when the geocoder
# placed it in Columbia by mistake.
FAR_TOWN = re.compile(r"\b(Jefferson City|Lincoln University|Fulton|Boonville|Moberly|Mexico,? MO|Fayette|Holts Summit|"
                      r"Kansas City|St\.? Louis|Springfield|Sedalia|Kirksville|Warrensburg)\b", re.I)

S = requests.Session()
S.headers["User-Agent"] = BROWSER_UA

# ----------------------------------------------------------------- helpers
def log(*a):
    print(*a, file=sys.stderr, flush=True)

LAST_HIT = {}
def get(url, **kw):
    """GET with a polite per-host gap and a retry on 429/5xx."""
    kw.setdefault("timeout", 30)
    host = url.split("/")[2]
    gap = 1.5 if "voxmagazine" in host else 0.3
    wait = gap - (time.time() - LAST_HIT.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    for attempt in range(3):
        LAST_HIT[host] = time.time()
        r = S.get(url, **kw)
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            time.sleep(8 * (attempt + 1))
            continue
        r.raise_for_status()
        return r
    return r

def strip_html(s, limit=500):
    if not s:
        return ""
    s = re.sub(r"<(script|style).*?</\1>", "", s, flags=re.S)
    s = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s).strip()
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0] + "…"
    return s

def clean_title(s):
    s = html.unescape(s or "").strip()
    return re.sub(r"\s+", " ", s)

def one_line(s, limit=160):
    """Plain single-line text for short fields (price, venue, address, organizer): no tags, no
    entities, lines joined with "; ". Placeholder values like N/A or TBD become None."""
    if not s or not isinstance(s, str):
        return s or None
    s = strip_html(s, 2000)
    s = "; ".join(x.strip(" ;,") for x in s.split("\n") if x.strip(" ;,"))
    s = re.sub(r"\s+", " ", s).strip()
    if re.fullmatch(r"(?i)(n/?a|none|tbd|tba|-+|\.)?", s):
        return None
    return s[:limit]

def iso(d):
    return d.astimezone(TZ).isoformat(timespec="seconds")

def parse_dt(s):
    """Parse an ISO-ish string into an aware datetime (Chicago if naive)."""
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=TZ)
    return d

def haversine_km(a, b):
    import math
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2-la1)/2)**2 + math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2
    return 6371 * 2 * math.asin(math.sqrt(h))

def norm_key(s):
    s = html.unescape(s or "").lower()
    s = re.sub(r"\b(the|a|an|at|with|and|&|live|presents?)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())

PHONE_RE = re.compile(r"(?:\+1[\s.-]?)?\(?(\d{3})\)?[\s.-]?(\d{3})[\s.-]?(\d{4})\b")
def find_phone(text):
    m = PHONE_RE.search(text or "")
    return f"({m.group(1)}) {m.group(2)}-{m.group(3)}" if m else None

def ld_events(html_text):
    out = []
    for b in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", html_text, re.S):
        try:
            d = json.loads(b)
        except Exception:
            continue
        stack = [d]
        while stack:
            x = stack.pop()
            if isinstance(x, dict):
                t = x.get("@type")
                if (isinstance(t, str) and t.endswith("Event")) or (isinstance(t, list) and "Event" in t):
                    out.append(x)
                stack.extend(x.values())
            elif isinstance(x, list):
                stack.extend(x)
    return out

# ----------------------------------------------------------------- caches
def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default

def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, path)

GEOCACHE_PATH = os.path.join(HERE, "cache", "geocode.json")
PAGECACHE_PATH = os.path.join(HERE, "cache", "pages.json")
os.makedirs(os.path.join(HERE, "cache"), exist_ok=True)
GEOCACHE = load_json(GEOCACHE_PATH, {})
PAGECACHE = load_json(PAGECACHE_PATH, {})
VENUES = load_json(os.path.join(HERE, "venues.json"), {})

def cached_page(url, max_age_days=14):
    ent = PAGECACHE.get(url)
    now = time.time()
    if ent and now - ent.get("t", 0) < max_age_days * 86400:
        return ent.get("body", "")
    try:
        body = get(url).text
    except Exception as e:
        log("  page fetch failed", url, e)
        body = ""
    PAGECACHE[url] = {"t": now, "body": body[:200000]}
    return body

# ----------------------------------------------------------------- geocoding
GEOCODE_BUDGET = {"n": 80}
LAST_NOMINATIM = [0.0]

def nominatim(q):
    if GEOCODE_BUDGET["n"] <= 0:
        return None
    wait = 1.1 - (time.time() - LAST_NOMINATIM[0])
    if wait > 0:
        time.sleep(wait)
    LAST_NOMINATIM[0] = time.time()
    GEOCODE_BUDGET["n"] -= 1
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": q, "format": "json", "limit": 1,
                                 "viewbox": "-92.55,39.10,-92.10,38.80", "bounded": 1},
                         headers={"User-Agent": UA}, timeout=20)
        r.raise_for_status()
        js = r.json()
    except Exception as e:
        log("  nominatim error", q, e)
        return None
    if not js:
        return None
    poi = js[0].get("addresstype") not in ("house", "building", "road", "residential", "postcode", "city", "town", "suburb", "neighbourhood")
    return {"lat": float(js[0]["lat"]), "lng": float(js[0]["lon"]),
            "name": (js[0].get("name") or None) if poi else None}

def venue_lookup(name):
    """Known venue table: exact or alias match, case-insensitive substring."""
    if not name:
        return None
    n = name.lower().strip()
    for key, v in VENUES.items():
        names = [key.lower()] + [a.lower() for a in v.get("aliases", [])]
        for cand in names:
            if n == cand or (len(cand) >= 6 and cand in n):
                return dict(v, canonical=key)
    return None

def geocode(venue, address):
    """Return (lat, lng, resolved_venue_name, resolved_address) or None."""
    v = venue_lookup(venue) or venue_lookup(address)
    if v and "lat" in v:
        return v["lat"], v["lng"], v.get("canonical") or venue, v.get("address") or address
    queries = []
    if address and re.search(r"\d", address):
        a = address if re.search(r"\bMO\b|Missouri|Columbia", address, re.I) else address + ", Columbia, MO"
        queries.append(a)
    if venue and venue.lower() not in ("columbia", "columbia, mo", "tbd", "tba", "online"):
        queries.append(f"{venue}, Columbia, MO")
    if v and v.get("address"):
        queries.insert(0, v["address"] + ", Columbia, MO")
    for q in queries:
        key = q.lower()
        if key in GEOCACHE:
            hit = GEOCACHE[key]
        else:
            hit = nominatim(q)
            if hit is None and GEOCODE_BUDGET["n"] <= 0:
                continue   # budget exhausted: don't cache a negative
            GEOCACHE[key] = hit
        if hit:
            return hit["lat"], hit["lng"], venue or hit.get("name"), address or (v or {}).get("address")
    return None

# ----------------------------------------------------------------- event record
def make_event(source, source_name, sid, title, start, end=None, all_day=False, time_tbd=False,
               venue=None, address=None, lat=None, lng=None, url=None, ticket_url=None,
               phone=None, price=None, category=None, image=None, description=None, organizer=None):
    if not title or not start:
        return None
    eid = hashlib.sha1(f"{source}:{sid}".encode()).hexdigest()[:16]
    return {
        "id": eid, "source": source, "sourceName": source_name,
        "title": one_line(clean_title(title), 160) or clean_title(title)[:160],
        "start": iso(start), "end": iso(end) if end else None,
        "allDay": bool(all_day), "timeTBD": bool(time_tbd),
        "venue": one_line(venue, 120),
        "address": one_line(address, 160),
        "lat": lat, "lng": lng,
        "url": url, "ticketUrl": ticket_url, "phone": phone, "price": one_line(price, 140),
        "category": category or "community", "imageUrl": image,
        "description": strip_html(description, 600) if description else None,
        "organizer": one_line(organizer, 120) if isinstance(organizer, str) else organizer,
        "audience": infer_audience(title, strip_html(description, 2000) if description else "", category or "community"),
        "categories": all_categories(title, description, category or "community",
                                     campus_ok=source in ("mizzou", "dbrl", "engage")),
    }

def all_categories(title, desc, primary, campus_ok=False):
    """Every category an event belongs to: the primary first, then any other rule that matches the
    title (or the first 200 characters of the description). An event can be music AND nightlife AND food."""
    t = f"{title} {strip_html(desc, 200) if desc else ''}".lower()
    cats = [primary]
    for cat, rx in CATEGORY_RULES:
        if cat in cats or (cat == "campus" and not campus_ok):
            continue
        if re.search(rx, t):
            cats.append(cat)
    return cats[:4]

CATEGORY_RULES = [
    ("party", r"\b((dance|costume|halloween|glow|foam|pool|block|release|launch|watch|viewing|after|pre|birthday|house|toga|darty|frat|white|masquerade|holiday|christmas|nye|new year'?s eve) party|parties|bollywood|desi night|afrobeats?|latin night|salsa night|reggaeton|club night|rave|dj set|djs?|fastpass|fast pass|night ?club|nightclub|silent disco|darty|bash|pregame|after ?party)\b|\bparty\b.*\b(dj|club|21\+|18\+|bar|tickets?|vip|bottle)\b"),
    ("sports", r"\b(football|basketball|volleyball|soccer|softball|baseball|wrestling|gymnastics|golf|tennis|swim|track|5k|10k|marathon|run\b|race|tigers? vs|vs\.?)\b"),
    ("music", r"\b(concert|live music|band|orchestra|symphony|choir|dj|jazz|tribute|tour|album|singer|acoustic|open mic|karaoke)\b"),
    ("nightlife", r"\b(bar|brewery|trivia|dance party|night out|21\+|18\+|pub crawl|happy hour)\b"),
    ("arts", r"\b(theatre|theater|gallery|art|museum|film|movie|comedy|improv|dance|ballet|opera|poetry|exhibit|craft)\b"),
    ("family", r"\b(kids|family|children|toddler|story ?time|teen|youth|trick.or.treat|trunk.or.treat|pumpkin|sensory)\b"),
    ("food", r"\b(food|brunch|dinner|tasting|wine|beer|coffee|cook|farmers? market|market|bbq|taco|festival of|oktoberfest)\b"),
    ("campus", r"\b(lecture|seminar|workshop|colloquium|symposium|webinar|career|research|class|course|registration|deadline|study|exam|student)\b"),
]
AUDIENCE_RULES = {
    "singles": r"\b(singles?|speed dating|mixer|meet ?up|meet new people|networking|social hour|happy hour|open mic|karaoke|trivia|dance party|night out|club night|latin night|salsa|swing dance|comedy|young professionals|newcomers|volunteer)\b",
    "couples": r"\b(date night|couples?|romantic|candlelight|wine|paint (and|&) sip|sip (and|&) paint|dinner|tasting|brunch|sunset|ballet|symphony|orchestra|jazz|theatre|theater|musical|gala|cocktail|chocolate|valentine|anniversary|stargazing|dance lessons?)\b",
    "groups": r"\b(tailgate|watch party|trivia|festival|fest|parade|tournament|game night|board games?|party|bar crawl|pub crawl|brewery|beer|5k|10k|run|race|market|karaoke|bowling|escape room|league|pickup|potluck|block party|homecoming|concert|show|live music|band|dj)\b",
    "family": r"\b(kids?|family|families|children|child|toddlers?|babies|baby|preschool|story ?time|teens?|youth|all ages|trick.or.treat|trunk.or.treat|pumpkin|sensory|petting zoo|craft|lego|puppet|school.age)\b",
}
AUDIENCE_DEFAULT = {
    "party": ["singles", "groups"],
    "music": ["groups", "singles", "couples"], "nightlife": ["singles", "groups"],
    "food": ["couples", "groups"], "family": ["family", "groups"], "sports": ["groups", "family"],
    "arts": ["couples", "singles"], "campus": ["singles", "groups"], "community": ["groups"],
}
def infer_audience(title, desc, category):
    t = f"{title} {desc or ''}".lower()
    tags = [a for a, rx in AUDIENCE_RULES.items() if re.search(rx, t)]
    if "family" in tags and re.search(r"\b(21\+|18\+|bar|brewery|happy hour|cocktail)\b", t):
        tags.remove("family")
    if not tags:
        tags = list(AUDIENCE_DEFAULT.get(category, ["groups"]))
    elif category == "family" and "family" not in tags:
        tags.append("family")
    return tags

def infer_category(title, desc="", default="community", campus_ok=False):
    """Keyword categoriser. default=None returns None when nothing matches.
    The 'campus' guess (lecture, workshop, class...) is only used when campus_ok is set."""
    t = f"{title} {desc or ''}".lower()
    for cat, rx in CATEGORY_RULES:
        if cat == "campus" and not campus_ok:
            continue
        if re.search(rx, t):
            return cat
    return default

# ----------------------------------------------------------------- sources
def src_mizzou(days):
    """LiveWhale JSON (dates, cost) joined with RSS (coordinates, image, categories)."""
    out = []
    rss = {}
    try:
        x = get("https://calendar.missouri.edu/live/rss/events").text
        for it in re.findall(r"<item>(.*?)</item>", x, re.S):
            lid = re.search(r"<livewhale:id>(\d+)</livewhale:id>", it)
            if not lid:
                continue
            pt = re.search(r"<georss:point>([-\d.]+)\s+([-\d.]+)</georss:point>", it)
            fn = re.search(r"<georss:featurename>(.*?)</georss:featurename>", it, re.S)
            img = re.search(r"<livewhale:image>(.*?)</livewhale:image>", it)
            cats = re.search(r"<livewhale:categories>(.*?)</livewhale:categories>", it)
            desc = re.search(r"<description><!\[CDATA\[(.*?)\]\]></description>", it, re.S)
            ends = re.search(r"<livewhale:ends>(.*?)</livewhale:ends>", it)
            rss[lid.group(1)] = {
                "lat": float(pt.group(1)) if pt else None, "lng": float(pt.group(2)) if pt else None,
                "venue": html.unescape(fn.group(1)).strip() if fn else None,
                "image": img.group(1) if img and "localistImg" not in img.group(1) else None,
                "cats": html.unescape(cats.group(1)) if cats else "",
                "desc": desc.group(1) if desc else "",
                "ends": ends.group(1) if ends else None,
            }
    except Exception as e:
        log("  mizzou rss failed:", e)
    horizon = dt.datetime.now(TZ) + dt.timedelta(days=days)
    for page in range(1, 12):
        try:
            js = get(f"https://calendar.missouri.edu/live/json/events?page={page}").json()
        except Exception as e:
            log("  mizzou json page", page, "failed:", e); break
        data = js.get("data", [])
        if not data:
            break
        for it in data:
            if it.get("is_canceled") or it.get("is_online"):
                continue
            start = parse_dt(it.get("date_utc", "").replace(" ", "T") + "+00:00") if it.get("date_utc") else None
            end = parse_dt(it.get("date2_utc", "").replace(" ", "T") + "+00:00") if it.get("date2_utc") else None
            if not start:
                continue
            lid = str(it.get("id"))
            r = rss.get(lid, {})
            title = clean_title(it.get("title"))
            group = (it.get("url") or "").split("calendar.missouri.edu/")[-1].split("/")[0].replace("_", " ").replace("-", " ")
            if group == "academic calendar" or re.search(r"\b(due|deadline|applications? (open|close)|last day to)\b", title, re.I):
                continue   # deadlines, not events people go to
            venue_name = (rss.get(str(it.get("id")), {}).get("venue") or "").strip()
            if re.match(r"^(virtual|online|hybrid|zoom|tbd|tba|varies|various)\b", venue_name, re.I) or "St Louis" in venue_name or "Kansas City" in venue_name:
                continue
            cat = "sports" if group == "athletics" else infer_category(title, r.get("cats", ""), "campus", campus_ok=True)
            if group == "athletics" and " at " in title and "vs" not in title.lower():
                continue   # "Missouri at X" = away game, not in Columbia
            cost = str(it.get("cost") or "").strip() or None
            out.append(make_event("mizzou", "Mizzou Calendar", lid, title, start, end,
                                  all_day=bool(it.get("is_all_day")),
                                  venue=r.get("venue"), lat=r.get("lat"), lng=r.get("lng"),
                                  url=it.get("url"), price=cost, category=cat,
                                  image=r.get("image"), description=r.get("desc"),
                                  organizer=group.title() if group else "University of Missouri"))
        last = parse_dt(data[-1].get("date_utc", "").replace(" ", "T") + "+00:00")
        if last and last > horizon:
            break
    return out

VISIT_CATS = {239: "arts", 244: "arts", 240: "arts", 241: "campus", 234: "family", 235: "community",
              233: "arts", 228: "food", 238: "community", 301: "community", 327: "community",
              229: "family", 230: "music", 232: "nightlife", 236: "community", 231: "arts",
              237: "community", 243: "sports"}
def src_visitcolumbia(days):
    out = []
    today = dt.datetime.now(TZ).strftime("%Y%m%d")
    horizon = (dt.datetime.now(TZ) + dt.timedelta(days=days)).strftime("%Y%m%d")
    items = []
    for page in (1, 2, 3):
        try:
            r = get(f"https://www.visitcolumbiamo.com/wp-json/wp/v2/event?per_page=100&page={page}&orderby=modified&order=desc")
        except Exception as e:
            log("  visitcolumbia page", page, "failed:", e); break
        js = r.json()
        if not js:
            break
        items += js
        if len(js) < 100:
            break
    for it in items:
        acf = it.get("acf") or {}
        sd, ed = acf.get("start_date") or "", acf.get("end_date") or sd
        if not sd or ed < today or sd > horizon:
            continue
        st, et = acf.get("start_time") or "", acf.get("end_time") or ""
        start = parse_dt(f"{sd[:4]}-{sd[4:6]}-{sd[6:]}T{st or '00:00:00'}")
        end = parse_dt(f"{ed[:4]}-{ed[4:6]}-{ed[6:]}T{et}") if et else None
        link = it.get("link")
        page = cached_page(link) if link else ""
        m = re.search(r'google\.com/maps/dir/([^"\'<>]+)', page)
        address = html.unescape(requests.utils.unquote(m.group(1)).replace("+", " ")) if m else None
        # venue: text right after "Location" / "Venue" heading, else from title " at X"
        venue = None
        mv = re.search(r'<h[2-6][^>]*>\s*(?:Location|Venue|Where)\s*</h[2-6]>\s*(?:<[^>]+>\s*)*([^<]{3,80})', page, re.I)
        if mv:
            venue = html.unescape(mv.group(1)).strip()
        ttl = clean_title(it["title"]["rendered"])
        if not venue:
            mt = re.search(r"\s(?:at|@)\s+([A-Z][^|:\-–]{2,60})$", ttl) or re.search(r"\s[–\-|]\s+([A-Z][^|:\-–]{2,60})$", ttl)
            venue = mt.group(1).strip() if mt else None
        if venue and re.match(r"^(columbia|downtown columbia)\b", venue, re.I):
            venue = None
        vcats = [VISIT_CATS.get(c) for c in it.get("event-category", []) if VISIT_CATS.get(c)]
        if "sports" in vcats:
            cat = "sports"
        else:
            guess = infer_category(ttl, "", None)
            cat = guess or (vcats[0] if vcats else infer_category(ttl, it.get("content", {}).get("rendered", "")))
        img = None
        yj = it.get("yoast_head_json") or {}
        if yj.get("og_image"):
            img = yj["og_image"][0].get("url")
        out.append(make_event("visitcolumbia", "Visit Columbia", it["id"], ttl, start, end,
                              all_day=not st, time_tbd=not st, venue=venue, address=address, url=link,
                              price="Free" if 242 in it.get("event-category", []) else None,
                              category=cat, image=img, description=it.get("content", {}).get("rendered"),
                              phone=find_phone(strip_html(page, 100000) if page else "")))
    return out

def src_eventbrite(days):
    out = []
    seen = set()
    for page in (1, 2, 3):
        try:
            h = get(f"https://www.eventbrite.com/d/mo--columbia/all-events/?page={page}").text
        except Exception as e:
            log("  eventbrite page", page, "failed:", e); break
        m = re.search(r"window\.__SERVER_DATA__\s*=\s*(\{.*?\});\s*\n", h, re.S)
        events = []
        if m:
            try:
                d = json.loads(m.group(1))
                stack = [d]
                while stack:
                    x = stack.pop()
                    if isinstance(x, dict):
                        if "start_date" in x and "name" in x and "url" in x:
                            events.append(x)
                        else:
                            stack.extend(x.values())
                    elif isinstance(x, list):
                        stack.extend(x)
            except Exception as e:
                log("  eventbrite server data parse failed:", e)
        for e in events:
            if e.get("url") in seen or e.get("is_online_event"):
                continue
            seen.add(e.get("url"))
            pv = e.get("primary_venue") or {}
            addr = pv.get("address") or {}
            city = (addr.get("city") or "").lower()
            if city and city != "columbia":
                continue
            start = parse_dt(f"{e['start_date']}T{e.get('start_time') or '00:00'}")
            end = parse_dt(f"{e.get('end_date') or e['start_date']}T{e.get('end_time')}") if e.get("end_time") else None
            lat = float(addr["latitude"]) if addr.get("latitude") else None
            lng = float(addr["longitude"]) if addr.get("longitude") else None
            img = ((e.get("image") or {}).get("url"))
            price = None
            ta = e.get("ticket_availability") or {}
            if ta.get("is_free"):
                price = "Free"
            elif ta.get("minimum_ticket_price", {}).get("display"):
                price = "From " + ta["minimum_ticket_price"]["display"]
            out.append(make_event("eventbrite", "Eventbrite", e.get("id") or e["url"], e["name"], start, end,
                                  time_tbd=not e.get("start_time"), venue=pv.get("name"),
                                  address=addr.get("localized_address_display"), lat=lat, lng=lng,
                                  url=e["url"], ticket_url=e["url"], price=price,
                                  category=infer_category(e["name"], e.get("summary", "")),
                                  image=img, description=e.get("summary")))
    return out

def src_allevents(days):
    out = []
    seen = set()
    for page in (1, 2, 3, 4):
        try:
            h = get(f"https://allevents.in/columbia-mo/all?page={page}").text
        except Exception as e:
            log("  allevents page", page, "failed:", e); break
        evs = ld_events(h)
        if not evs:
            break
        for e in evs:
            url = e.get("url")
            if not url or url in seen:
                continue
            seen.add(url)
            loc = e.get("location") if isinstance(e.get("location"), dict) else {}
            addr = loc.get("address") if isinstance(loc.get("address"), dict) else {}
            if (addr.get("addressLocality") or "").lower() not in ("columbia", ""):
                continue
            # time from the card text: "Sat, 24 Oct, 2026 - 09:00 AM". The window around the link also holds the
            # neighbouring cards, so only take a time whose date is this event's own date (own card first).
            sd = (e.get("startDate") or "")[:10]
            if not sd:
                continue
            i = h.find(url)
            mt = None
            if i >= 0:
                for seg in (strip_html(h[i:i+2500], 100000), strip_html(h[max(0, i-1500):i+2500], 100000)):
                    for m in re.finditer(r"\b(\d{1,2}\s+[A-Z][a-z]{2}),?\s+(\d{4})\s*-\s*(\d{1,2}:\d{2}\s*[AP]M)", seg):
                        try:
                            if dt.datetime.strptime(f"{m.group(1)} {m.group(2)}", "%d %b %Y").date().isoformat() == sd:
                                mt = m
                                break
                        except ValueError:
                            continue
                    if mt:
                        break
            if mt:
                t = dt.datetime.strptime(mt.group(3).replace(" ", ""), "%I:%M%p").time()
                start = dt.datetime.combine(dt.date.fromisoformat(sd), t, TZ)
                # 1 to 6 AM on AllEvents is almost always a data-entry slip ("Cookies with Santa" at 5:10 AM)
                tbd = 1 <= t.hour < 6
            else:
                start = parse_dt(e.get("startDate")) if "T" in (e.get("startDate") or "") else dt.datetime.combine(dt.date.fromisoformat(sd), dt.time(0, 0), TZ)
                tbd = "T" not in (e.get("startDate") or "")
            geo = loc.get("geo") or {}
            lat = float(geo["latitude"]) if geo.get("latitude") else None
            lng = float(geo["longitude"]) if geo.get("longitude") else None
            vname = loc.get("name") or ""
            if re.match(r"^\d", vname):      # name is really an address
                vname = ""
            address = addr.get("streetAddress") or (loc.get("name") if re.match(r"^\d", loc.get("name") or "") else None)
            img = e.get("image") if isinstance(e.get("image"), str) else (e.get("image") or [None])[0] if isinstance(e.get("image"), list) else None
            out.append(make_event("allevents", "AllEvents (Facebook & more)", url, e.get("name"), start,
                                  time_tbd=tbd, venue=vname or None, address=address, lat=lat, lng=lng,
                                  url=url, category=infer_category(e.get("name"), e.get("description", "")),
                                  image=img, description=e.get("description")))
    return out

def src_baselocal(days):
    out = []
    try:
        h = get("https://baselocal.com/mo/columbia/events/").text
    except Exception as e:
        log("  baselocal failed:", e); return out
    for e in ld_events(h):
        loc = e.get("location") if isinstance(e.get("location"), dict) else {}
        addr = loc.get("address") if isinstance(loc.get("address"), dict) else {}
        if (addr.get("addressLocality") or "Columbia").lower() != "columbia":
            continue
        start = parse_dt(e.get("startDate"))
        if not start:
            continue
        end = parse_dt(e.get("endDate"))
        offers = e.get("offers") or {}
        price = None
        if isinstance(offers, dict):
            p = offers.get("price")
            if p is not None:
                price = "Free" if str(p) in ("0", "0.0", "0.00") else f"${p}"
        url = e.get("url") or ""
        ext = None
        if "baselocal.com" in url:
            # the card links out somewhere; try to find an external link near the card
            i = h.find(url.split("#")[-1])
            m = re.search(r'href="(https?://(?!baselocal\.com)[^"]+)"', h[i:i+4000]) if i >= 0 else None
            ext = m.group(1) if m else None
        out.append(make_event("baselocal", "Base Local", url, e.get("name"), start, end,
                              venue=loc.get("name"), address=addr.get("streetAddress"),
                              url=ext or url, price=price,
                              category=infer_category(e.get("name"), e.get("description", "")),
                              image=e.get("image") if isinstance(e.get("image"), str) else None,
                              description=e.get("description"), organizer=(e.get("organizer") or {}).get("name") if isinstance(e.get("organizer"), dict) else None))
    return out

def src_bluenote(days):
    out = []
    for site, name, phone in (("https://thebluenote.com", "The Blue Note", "(573) 874-1944"),
                              ("https://rosemusichall.com", "Rose Music Hall", "(573) 874-1944")):
        try:
            h = get(site + "/calendar/").text
        except Exception as e:
            log("  bluenote calendar failed:", site, e); continue
        seen = set()
        for m in re.finditer(r'href="(%s/event/[^"]+)"' % re.escape(site), h):
            url = m.group(1)
            if url in seen:
                continue
            seen.add(url)
            i = m.end()
            card = h[i:i+6000]
            # stop at the next show's link: a card without "presented by" or supporting acts would otherwise
            # borrow the next card's (the Kay Brothers Christmas showed Latin Night's line)
            nxt = re.search(r'href="%s/event/(?!%s")' % (re.escape(site), re.escape(url.split("/event/", 1)[1])), card)
            if nxt:
                card = card[:nxt.start()]
            def field(cls):
                mm = re.search(r'class="event-%s"[^>]*>\s*(.*?)\s*</div>' % cls, card, re.S)
                return strip_html(mm.group(1), 300) if mm else None
            title, venue, date, acts, pres = field("title"), field("venue"), field("date"), field("supporting-acts"), field("presented-by")
            if not title or not date:
                continue
            try:
                day = dt.datetime.strptime(date.strip(), "%B %d, %Y").date()
            except ValueError:
                continue
            page = cached_page(url)
            text = strip_html(page, 100000)
            mt = re.search(r"(?:Show|Starts|Showtime)[:\s]*(\d{1,2}(?::\d{2})?\s*[ap]m)", text, re.I) or \
                 re.search(r"Doors(?: Open)?[:\s]*(\d{1,2}(?::\d{2})?\s*[ap]m)", text, re.I)
            tbd = mt is None
            if mt:
                ts = mt.group(1).lower().replace(" ", "")
                fmt = "%I:%M%p" if ":" in ts else "%I%p"
                t = dt.datetime.strptime(ts, fmt).time()
            else:
                t = dt.time(19, 0)
            start = dt.datetime.combine(day, t, TZ)
            tk = re.search(r'href="(https?://(?:www\.)?(?:ticketmaster|etix|seetickets|ticketweb|eventbrite|dice|tixr|axs)\.[^"]+)"', card + page)
            pr = re.search(r"\$\s?\d{1,3}(?:\.\d{2})?(?:\s*[-–]\s*\$?\s?\d{1,3}(?:\.\d{2})?)?", text)
            img = re.search(r'<img[^>]+src="([^"]+wp-content/uploads[^"]+)"', h[max(0, i-3000):i+3000])
            desc = " · ".join(x for x in (pres, acts) if x)
            out.append(make_event("bluenote", name, url, title, start, time_tbd=tbd,
                                  venue=venue or name, url=url, ticket_url=tk.group(1) if tk else url,
                                  phone=phone, price=pr.group(0) if pr else None,
                                  category="music" if "comedy" not in (title + desc).lower() else "arts",
                                  image=img.group(1) if img else None, description=desc or None,
                                  organizer=pres))
    return out

def src_dbrl(days):
    out = []
    req = json.dumps({"private": False, "date": dt.datetime.now(TZ).strftime("%Y-%m-%d"),
                      "days": min(days, 60), "locations": [], "ages": [], "types": []})
    try:
        js = get("https://events.dbrl.org/eeventcaldata", params={"event_type": 0, "req": req},
                 headers={"Accept": "application/json"}).json()
    except Exception as e:
        log("  dbrl failed:", e); return out
    for it in js:
        loc = (it.get("location") or "").strip()
        if loc in ("Callaway County Public Library", "Holts Summit Public Library", "Southern Boone County Public Library"):
            continue
        if re.search(r"\b(Sturgeon|Hallsville|Harrisburg|Rocheport|Centralia|Ashland|Fulton|Holts Summit|online)\b", f"{loc} {it.get('venue_description') or ''}", re.I):
            continue
        if str(it.get("private_event")) in ("1", "True", "true") or str(it.get("venue_type", "")).lower() == "online":
            continue
        start = parse_dt(it.get("event_start", "").replace(" ", "T"))
        end = parse_dt(it.get("event_end", "").replace(" ", "T"))
        img = it.get("image")
        img_url = f"https://d4804za1f1gw.cloudfront.net/wp-content/uploads/sites/{img}" if False else None
        price = "Free"
        if it.get("registration_cost") and str(it["registration_cost"]) not in ("0", "0.00", "", "None"):
            price = f"${it['registration_cost']}"
        title = clean_title(it.get("title"))
        cat = infer_category(title, it.get("description", ""), "family" if re.search(r"Babies|Toddlers|Preschool|School-Age", it.get("ages") or "") else "community", campus_ok=True)
        out.append(make_event("dbrl", "Daniel Boone Regional Library", it.get("id"), title, start, end,
                              venue=loc + (f" · {it['venue_room']}" if it.get("venue_room") else ""),
                              url=it.get("url") or f"https://events.dbrl.org/event/{it.get('id')}",
                              price=price, category=cat, image=img_url,
                              description=it.get("description") or it.get("long_description"),
                              organizer="Daniel Boone Regional Library",
                              phone="(573) 443-3161" if loc.startswith("Columbia Public") else None))
    return out

POSH_GROUPS = {
    # posh.vip group slug -> (display name, venue, address, phone)
    "myhouse-1": ("MyHouse", "MyHouse Nightclub", "119 S 7th St, Columbia, MO 65201", None),
}
def src_posh(days):
    """Posh (posh.vip) ticketing pages for downtown clubs and party promoters."""
    out = []
    now = dt.datetime.now(dt.timezone.utc)
    for slug, (name, venue, address, phone) in POSH_GROUPS.items():
        try:
            js = get(f"https://posh.vip/api/web/v2/util/group_url/{slug}", headers={"Accept": "application/json"}).json()
        except Exception as e:
            log("  posh", slug, "failed:", e); continue
        for e in js.get("events", []):
            if e.get("status") not in (None, "live"):
                continue
            start = parse_dt(e.get("startUtc") or e.get("start"))
            end = parse_dt(e.get("endUtc") or e.get("end"))
            if not start or start < now - dt.timedelta(hours=6):
                continue
            v = e.get("venue") or {}
            prices = [t.get("price") for t in e.get("ticketGroups", []) if isinstance(t, dict) and t.get("price") is not None]
            price = None
            if prices:
                lo = min(prices)
                price = "Free" if lo == 0 else f"From ${lo:g}"
            title = clean_title(e.get("name"))
            desc = e.get("description") or ""
            if re.match(r"^\s*fast ?pass", title, re.I):
                start = start.astimezone(TZ).replace(hour=22, minute=0)
                end = None
                title = re.sub(r"^\s*fast ?pass:?\s*", f"{name} ", title, flags=re.I) + " Night"
                desc = (desc + " Ticket is a FastPass to skip the line; doors are usually around 10 PM.").strip()
            out.append(make_event("posh", f"{name} (Posh)", e.get("id") or e.get("url"), title, start, end,
                                  venue=v.get("name") or venue, address=v.get("address") or address,
                                  url=f"https://posh.vip/e/{e.get('url')}", ticket_url=f"https://posh.vip/e/{e.get('url')}",
                                  phone=phone, price=price,
                                  category=infer_category(title, desc, "party"),
                                  image=e.get("flyer"), description=desc, organizer=name))
    return out

TRIBE_SITES = {
    # The Events Calendar (WordPress) REST sites: slug -> (display name, default venue, address)
    "cooperslanding": ("Cooper's Landing", "https://cooperslandingmo.com", "Cooper's Landing", "11505 Smith Hatchery Rd, Columbia, MO 65203"),
    "jabberwocky": ("Jabberwocky Studios", "https://jabberwockystudios.org", "Jabberwocky Studios", "1308 Grand Ave, Columbia, MO 65203"),
}
def src_tribe(days):
    out = []
    end_date = (dt.datetime.now(TZ) + dt.timedelta(days=days)).strftime("%Y-%m-%d")
    for key, (name, base, venue_default, address_default) in TRIBE_SITES.items():
        page = 1
        while page <= 5:
            try:
                js = get(f"{base}/wp-json/tribe/events/v1/events", params={"per_page": 50, "page": page, "end_date": end_date}).json()
            except Exception as e:
                log("  tribe", key, "page", page, "failed:", e); break
            for e in js.get("events", []):
                if e.get("is_virtual") or e.get("hide_from_listings"):
                    continue
                start = parse_dt(e.get("start_date", "").replace(" ", "T"))
                end = parse_dt(e.get("end_date", "").replace(" ", "T"))
                v = e.get("venue") or {}
                if isinstance(v, list):
                    v = v[0] if v else {}
                lat = float(v["geo_lat"]) if v.get("geo_lat") else None
                lng = float(v["geo_lng"]) if v.get("geo_lng") else None
                cats = [c.get("name", "") for c in e.get("categories", [])]
                title = clean_title(e.get("title"))
                cl = " ".join(cats).lower()
                if "music" in cl or "concert" in cl:
                    cat = "music"
                elif "food" in cl or "truck" in cl:
                    cat = "food"
                elif "trivia" in cl or "karaoke" in cl:
                    cat = "nightlife"
                else:
                    cat = infer_category(title, e.get("description", ""), "community")
                cost = (e.get("cost") or "").strip() or None
                out.append(make_event(key, name, e.get("id"), title, start, end, all_day=bool(e.get("all_day")),
                                      venue=v.get("venue") or venue_default,
                                      address=v.get("address") or address_default, lat=lat, lng=lng,
                                      url=e.get("website") or e.get("url"), price=cost, category=cat,
                                      image=(e.get("image") or {}).get("url") if isinstance(e.get("image"), dict) else None,
                                      description=e.get("description") or e.get("excerpt"), organizer=name))
            if page >= int(js.get("total_pages") or 1):
                break
            page += 1
    return out

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                       "august", "september", "october", "november", "december"], 1)}
def _vox_date(text):
    m = re.search(r"([A-Z][a-z]+),\s+([A-Z][a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,\s+(\d{4})", text)
    if not m or m.group(2).lower() not in MONTHS:
        return None
    return dt.date(int(m.group(4)), MONTHS[m.group(2).lower()], int(m.group(3)))

def _vox_times(text):
    m = re.search(r"@\s*(\d{1,2}(?::\d{2})?\s*[ap]m)(?:\s*[–-]\s*(\d{1,2}(?::\d{2})?\s*[ap]m))?", text, re.I)
    def t(x):
        if not x:
            return None
        x = x.lower().replace(" ", "")
        return dt.datetime.strptime(x, "%I:%M%p" if ":" in x else "%I%p").time()
    return (t(m.group(1)), t(m.group(2))) if m else (None, None)

def src_vox(days):
    """Vox Magazine community calendar (TownNews). Listing cards only: no per-event fetch,
    because voxmagazine.com rate-limits hard. Recurring schedules are expanded week by week."""
    out = []
    today = dt.datetime.now(TZ).date()
    horizon = today + dt.timedelta(days=days)
    seen = set()
    for offset in (0, 50, 100, 150):
        try:
            h = get("https://www.voxmagazine.com/calendar/search/",
                    params={"f": "json", "l": 50, "o": offset, "s": "start_time", "sd": "asc", "d1": today.isoformat()}).text
        except Exception as e:
            log("  vox page", offset, "failed:", e); break
        cards = re.split(r'(?=<div class="card-container)', h)
        found = 0
        for c in cards:
            m = re.search(r'href="(/calendar/[^"]+/event_[^"]+\.html)"', c)
            if not m or m.group(1) in seen:
                continue
            seen.add(m.group(1)); found += 1
            def field(cls, limit=300):
                mm = re.search(r'class="card-%s[^"]*"[^>]*>(.*?)</div>' % cls, c, re.S)
                return strip_html(mm.group(1), limit) if mm else None
            title = field("headline", 160)
            venue = field("venue", 120)
            cost = field("cost", 60)
            lead = field("lead", 600)
            img = re.search(r'<img[^>]+(?:data-src|src)="(https://bloximages[^"]+)"', c)
            url = "https://www.voxmagazine.com" + m.group(1)
            if not title:
                continue
            schedules = re.findall(r'<li class="schedule">\s*<small>(.*?)</small>', c, re.S)
            dates = []
            for sch in schedules:
                sch = html.unescape(re.sub(r"<[^>]+>", " ", sch))
                st, et = _vox_times(sch)
                first = _vox_date(sch)
                if not first:
                    continue
                rep = re.search(r"repeat(?:s|ed)\s+every\s+(\d+\s+)?weeks?\s+on\s+([A-Za-z]+).*?until\s+(.*)$", sch, re.I)
                if rep:
                    until = _vox_date(rep.group(3)) or horizon
                    step = int((rep.group(1) or "1").strip()) * 7
                    d = first
                    while d < today:
                        d += dt.timedelta(days=step)
                    while d <= min(until, horizon):
                        dates.append((d, st, et)); d += dt.timedelta(days=step)
                else:
                    dates.append((first, st, et))
            # One listed date, but the text says more: "December 3, 4 & 5 | 6–8:30 PM" (O Holy Lights)
            if len(dates) == 1 and lead:
                ml = re.match(r"\s*([A-Z][a-z]+)\s+(\d{1,2}(?:\s*,\s*\d{1,2})*\s*(?:,?\s*(?:&|and)\s*\d{1,2}))\b", lead)
                d0, st0, et0 = dates[0]
                if ml and ml.group(1).lower() == d0.strftime("%B").lower():
                    for n in sorted({int(x) for x in re.findall(r"\d{1,2}", ml.group(2))}):
                        try:
                            dn = d0.replace(day=n)
                        except ValueError:
                            continue
                        if dn > d0 and (dn - d0).days <= 14:
                            dates.append((dn, st0, et0))
            for d, st, et in dates:
                if d < today or d > horizon:
                    continue
                start = dt.datetime.combine(d, st or dt.time(0, 0), TZ)
                end = dt.datetime.combine(d, et, TZ) if et else None
                if end and end < start:
                    end += dt.timedelta(days=1)
                out.append(make_event("vox", "Vox Magazine Calendar", f"{m.group(1)}#{d.isoformat()}", title, start, end,
                                      all_day=st is None, time_tbd=st is None,
                                      venue=venue, url=url, price=cost or None,
                                      category=infer_category(title, lead or ""),
                                      image=img.group(1) if img else None, description=lead))
        if found == 0:
            break
    return out

# ----------------------------------------------------------------- public iCalendar feeds
ICS_SITES = {
    # key -> (display name, ICS url, venue, address, lat, lng, info url, default category)
    # Shanthi Mandir (Hindu Temple and Community Center of Mid-Missouri) publishes its poojas in a
    # public Google Calendar embedded at shanthimandir.missouri.org/events-calendar/.
    "shanthimandir": ("Shanthi Mandir", "https://calendar.google.com/calendar/ical/shanthimandir2005%40gmail.com/public/basic.ics",
                      "Shanthi Mandir", "2006 Holly Ave, Columbia, MO 65202", 38.97534, -92.30822,
                      "https://shanthimandir.missouri.org/events-calendar/", "community"),
    # Maplewood Barn Community Theatre (Nifong Park): Google Calendar embedded on maplewoodbarn.org/index.php/calendar/.
    # Shows run May-September as weekly recurring rules.
    "maplewoodbarn": ("Maplewood Barn Theatre", "https://calendar.google.com/calendar/ical/maplewoodbarntheatre%40gmail.com/public/basic.ics",
                      "Maplewood Barn Theatre", "2900 E Nifong Blvd, Columbia, MO 65201", 38.90876, -92.29616,
                      "https://maplewoodbarn.org/index.php/calendar/", "arts"),
    # The Arcade District (Fay St: The Tokyo Club, arcade bar, comedy, DJ nights): GoDaddy calendar widget backed by Google Calendar.
    "arcadedistrict": ("The Arcade District", "https://calendar.google.com/calendar/ical/jv0v6af2rpdhnicccjkgfa644k%40group.calendar.google.com/public/basic.ics",
                       "The Arcade District", "602 Fay St, Columbia, MO 65201", 38.95781, -92.32236,
                       "https://thearcadedistrict.org/", "nightlife"),
    # Columbia Farmers Market (Events Manager plugin feed; LOCATION is a Google Maps link, so the venue is fixed here)
    "farmersmarket": ("Columbia Farmers Market", "https://columbiafarmersmarket.org/events.ics",
                      "Columbia Farmers Market", "1769 W Ash St, Columbia, MO 65203", 38.9546, -92.3625,
                      "https://columbiafarmersmarket.org/", "food"),
    # Game stores: Magic, D&D, board games, paint nights (Nov 2026). Joomla DPCalendar "root" = all 16 calendars.
    "valhallasgate": ("Valhalla's Gate", "https://www.valhallasgate.com/index.php?option=com_dpcalendar&task=ical.download&id=root",
                      "Valhalla's Gate", "2525 Bernadette Dr, Columbia, MO 65203", 38.9669274, -92.3764089,
                      "https://www.valhallasgate.com/", "community"),
    # Board-game cafe and bar downtown; Google Calendar embedded on hexagonalley.com/events/.
    "hexagonalley": ("Hexagon Alley", "https://calendar.google.com/calendar/ical/9597bab5e76f2a5b6f8db116ff76296fb357aa3eb1eca8271c9d7e4361797877%40group.calendar.google.com/public/basic.ics",
                     "Hexagon Alley", "111 S 9th St, Columbia, MO 65201", 38.9504, -92.328,
                     "https://hexagonalley.com/events/", "community"),
}
ICS_SITE_SKIP = {
    "hexagonalley": re.compile(r"\b(late open|open late|opens? at|closed|private)\b", re.I),
    "valhallasgate": re.compile(r"\b(closed|store hours|private)\b", re.I),
    "maplewoodbarn": re.compile(r"\b(board meeting|director application|application|board|work day|strike|load[- ]?in|rehearsal)\b", re.I),
    "arcadedistrict": re.compile(r"\b(closed|private event|private party)\b", re.I),
}
ICS_SKIP = re.compile(r"\b(temple\s+(open|closed)|open\s+hours|closed)\b", re.I)
ICS_BLURB = {
    "shanthimandir": "At Shanthi Mandir, the Hindu Temple and Community Center of Mid-Missouri. Everyone is welcome; "
                     "regular poojas are led by volunteers and can be sponsored. Details: shanthimandir.missouri.org",
}

def _ics_unescape(s):
    return (s or "").replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\").strip()

def _ics_datetime(params, val):
    """DTSTART/DTEND value -> (aware datetime in Chicago, is_all_day)."""
    val = val.strip()
    tz = TZ
    if params.get("TZID"):
        try:
            tz = ZoneInfo(params["TZID"])
        except Exception:
            pass
    if len(val) == 8 and val.isdigit():
        return dt.datetime(int(val[:4]), int(val[4:6]), int(val[6:8]), tzinfo=TZ), True
    utc = val.endswith("Z")
    val = val.rstrip("Z")
    d = dt.datetime.strptime(val, "%Y%m%dT%H%M%S")
    d = d.replace(tzinfo=dt.timezone.utc).astimezone(TZ) if utc else d.replace(tzinfo=tz).astimezone(TZ)
    return d, False

# ----------------------------------------------------------------- MU Engage (student organizations)
ENGAGE_ICS = "https://engage.missouri.edu/ical/missouri/ical_missouri.ics"
# Engage event_type → our category. Business meetings and academic deadlines aren't events for the public.
ENGAGE_TYPES = {"Learning": "campus", "Social": "community", "Athletics": "sports", "Service": "community",
                "Cultural": "community", "Arts & Music": "arts", "Spirituality": "religious", "Fundraising": "community"}
ENGAGE_SKIP_TYPES = {"Group Business", "Academic Calendar"}
ENGAGE_NO_PLACE = re.compile(r"^(sign in|online|virtual|zoom|tbd|tba|various|columbia\b|$)", re.I)
ENGAGE_BOILER = re.compile(r"The University of Missouri strives for all events to be inclusive.*?(?=\n---|$)|\n?---\s*\nEvent Details:.*$", re.S)


def engage_place(loc):
    """'Rectangle Space - MU Student Center, Columbia, MO 65201,' → (shown venue, building to map, address)."""
    parts = [p.strip() for p in loc.split(",") if p.strip()]
    if not parts:
        return None, None, None
    shown = parts[0].strip(" |")
    building = shown
    if " - " in building:   # "Rectangle Space - MU Student Center": map the building
        a, b = building.rsplit(" - ", 1)
        building = b if re.search(r"center|hall|building|library|stadium|arena|auditorium|rec", b, re.I) else a
    building = re.sub(r"(?i)\b(room|rm\.?)\s*[\w-]+", "", building)
    building = re.sub(r":.*$", "", building)                                   # "Agriculture Building: 2-64"
    building = re.sub(r"(?i)\s+(lobby|atrium|ballroom|basement)$", "", building)
    building = re.sub(r"^[A-Za-z]?\d+[A-Za-z]*\s+|\s+[A-Za-z]?\d+[A-Za-z]*$", "", building).strip(" -|")   # room numbers
    building = re.sub(r"(?i)^(mizzou |mu )?student center$", "MU Student Center", building)
    address = ", ".join(parts[1:]) or None
    return shown, building or shown, address


def src_engage(days):
    """MU Engage (CampusGroups): every student organization's events, from the public campus-wide .ics.
    Only events with a public location: many hide it behind a Mizzou sign-in, and online ones have no map spot."""
    try:
        text = get(ENGAGE_ICS).text.replace("\r\n", "\n")
    except Exception as e:
        log("  engage failed:", e); return []
    text = re.sub(r"\n[ \t]", "", text)
    now = dt.datetime.now(TZ)
    horizon = now + dt.timedelta(days=days)
    out = []
    for block in text.split("BEGIN:VEVENT")[1:]:
        block = block.split("END:VEVENT")[0]
        props = {}
        for line in block.split("\n"):
            if ":" not in line:
                continue
            head, val = line.split(":", 1)
            parts = head.split(";")
            params = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
            props.setdefault(parts[0], []).append((params, val))
        cats = {}
        for params, val in props.get("CATEGORIES", []):
            kind = params.get("X-CG-CATEGORY", "")
            cats[kind] = val.split(":", 1)[1].strip() if ":" in val and kind == "" else val.strip()
        etype = cats.get("event_type", "")
        if etype in ENGAGE_SKIP_TYPES:
            continue
        loc = _ics_unescape(props.get("LOCATION", [({}, "")])[0][1]).strip()
        if ENGAGE_NO_PLACE.search(loc):
            continue
        summary = _ics_unescape(props.get("SUMMARY", [({}, "")])[0][1]).strip()
        if not summary or ICS_SKIP.search(summary) or "DTSTART" not in props:
            continue
        try:
            start, all_day = _ics_datetime(*props["DTSTART"][0])
            end = _ics_datetime(*props["DTEND"][0])[0] if "DTEND" in props else None
        except Exception:
            continue
        start, end = start.astimezone(TZ) if start.tzinfo else start, (end.astimezone(TZ) if end and end.tzinfo else end)
        if (end or start) < now - dt.timedelta(hours=6) or start > horizon:
            continue
        shown, building, address = engage_place(loc)
        if not shown or ENGAGE_NO_PLACE.search(shown) or shown.startswith("http"):
            continue
        org = re.search(r'CN="?([^":]+)', next((h for h in block.split("\n") if h.startswith("ORGANIZER")), ""))
        desc = _ics_unescape(props.get("DESCRIPTION", [({}, "")])[0][1])
        desc = ENGAGE_BOILER.sub("", desc).strip()
        known = venue_lookup(building) or {}
        ev = make_event("engage", "MU Engage · student organizations", props.get("UID", [({}, summary)])[0][1], summary,
                        start, end, all_day=all_day, venue=shown,
                        address=address if address and re.search(r"\d", address) else (known.get("address") or f"{building}, University of Missouri, Columbia, MO"),
                        lat=known.get("lat"), lng=known.get("lng"),
                        url=props.get("URL", [({}, None)])[0][1], category=ENGAGE_TYPES.get(etype, "campus"),
                        description=desc or None, organizer=org.group(1).strip() if org else None)
        if ev:
            ev["_geovenue"] = building   # geocode by the building, not "Rectangle Space - …"
            if "campus" not in ev["categories"]:
                ev["categories"] = (ev["categories"] + ["campus"])[:4]
            out.append(ev)
    return out


def src_ics(days):
    """One-off and recurring events from public .ics calendars. Recurring rules are expanded with
    dateutil when it is installed (the workflow installs it); without it only one-off dates are used."""
    try:
        from dateutil.rrule import rrulestr
    except ImportError:  # pragma: no cover
        rrulestr = None
        log("  ics: python-dateutil missing, recurring events skipped")
    out = []
    now = dt.datetime.now(TZ)
    horizon = now + dt.timedelta(days=days)
    for key, (name, url, venue, address, lat, lng, info, default_cat) in ICS_SITES.items():
        try:
            text = get(url).text.replace("\r\n", "\n")
        except Exception as e:
            log("  ics", key, "failed:", e); continue
        text = re.sub(r"\n[ \t]", "", text)          # unfold continuation lines
        for block in text.split("BEGIN:VEVENT")[1:]:
            block = block.split("END:VEVENT")[0]
            props = {}
            for line in block.split("\n"):
                if ":" not in line:
                    continue
                head, val = line.split(":", 1)
                parts = head.split(";")
                params = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
                props.setdefault(parts[0], []).append((params, val))
            summary = _ics_unescape(props.get("SUMMARY", [({}, "")])[0][1])
            if not summary or ICS_SKIP.search(summary) or (key in ICS_SITE_SKIP and ICS_SITE_SKIP[key].search(summary)) or props.get("STATUS", [({}, "")])[0][1].strip() == "CANCELLED":
                continue
            if "DTSTART" not in props:
                continue
            try:
                start, all_day = _ics_datetime(*props["DTSTART"][0])
                end = _ics_datetime(*props["DTEND"][0])[0] if "DTEND" in props else None
            except Exception:
                continue
            duration = (end - start) if end else dt.timedelta(days=1 if all_day else 0, hours=0 if all_day else 1, minutes=0 if all_day else 30)
            if duration.total_seconds() <= 0:
                duration = dt.timedelta(hours=1, minutes=30)
            exdates = set()
            for params, val in props.get("EXDATE", []):
                for v in val.split(","):
                    try:
                        exdates.add(_ics_datetime(params, v)[0].date())
                    except Exception:
                        pass
            occurrences = []
            if "RRULE" in props:
                if rrulestr:
                    try:
                        try:
                            rule = rrulestr(props["RRULE"][0][1].strip(), dtstart=start)
                            occurrences = list(rule.between(now - dt.timedelta(hours=3), horizon, inc=True))
                        except ValueError:
                            # UNTIL without a UTC "Z" next to a zoned DTSTART: expand in local wall time instead
                            rule = rrulestr(props["RRULE"][0][1].strip(), dtstart=start.replace(tzinfo=None))
                            occurrences = [o.replace(tzinfo=start.tzinfo) for o in rule.between(
                                (now - dt.timedelta(hours=3)).astimezone(start.tzinfo).replace(tzinfo=None),
                                horizon.astimezone(start.tzinfo).replace(tzinfo=None), inc=True)]
                    except Exception as e:
                        log("  ics", key, "rrule failed for", summary, e)
            elif now - dt.timedelta(hours=3) <= start <= horizon:
                occurrences = [start]
            uid = props.get("UID", [({}, summary)])[0][1].strip()
            desc = _ics_unescape(props.get("DESCRIPTION", [({}, "")])[0][1]) or ICS_BLURB.get(key)
            loc = _ics_unescape(props.get("LOCATION", [({}, "")])[0][1])
            if loc.startswith("http"):
                loc = ""   # a map link, not an address
            # An all-day entry whose text gives the time ("Show Starts At 7 PM", "Doors Open At 5 PM"):
            # use that time, so a New Year's Eve show is not listed at midnight.
            occ_all_day, occ_duration, at = all_day, duration, None
            if all_day and desc:
                mt = re.search(r"(?i)\b(?:show(?:\s+starts)?|starts|begins)\s*(?:at|@|:)?\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b", desc) or \
                     re.search(r"(?i)\bdoors?(?:\s+open)?\s*(?:at|@|:)?\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b", desc)
                if mt:
                    hh = int(mt.group(1)) % 12 + (12 if mt.group(3).lower() == "p" else 0)
                    at = dt.time(hh, int(mt.group(2) or 0))
                    occ_all_day, occ_duration = False, dt.timedelta(hours=3)
            for occ in occurrences:
                if occ.date() in exdates:
                    continue
                sid = f"{uid}:{occ:%Y%m%d%H%M}"
                if at:
                    occ = dt.datetime.combine(occ.date(), at, TZ)
                ev = make_event(key, name, sid, summary, occ, occ + occ_duration, all_day=occ_all_day,
                                venue=venue, address=loc or address, lat=lat, lng=lng, url=info,
                                category=infer_category(summary, desc or "", default_cat),
                                description=desc, organizer=name)
                if ev:
                    if key == "shanthimandir":
                        ev["audience"] = sorted(set(ev["audience"]) | {"family", "groups"})   # temple programs are for families too
                    out.append(ev)
    return out

# ----------------------------------------------------------------- hand-entered flyer events
def venue_lookup(name):
    """Row from feed/venues.json for a venue name (exact name or alias, case-insensitive), or None."""
    if not name:
        return None
    key = name.strip().lower()
    for vname, row in VENUES.items():
        if key == vname.lower() or key in [a.lower() for a in row.get("aliases", [])]:
            return dict(row, name=vname)
    for vname, row in VENUES.items():
        if len(key) > 4 and (key in vname.lower() or any(a.lower() in key for a in row.get("aliases", []) if len(a) > 4)):
            return dict(row, name=vname)
    return None

def src_extra(days):
    """feed/extra.json: events typed in from flyers. Minimal rows; the venue table fills the rest."""
    path = os.path.join(HERE, "extra.json")
    if not os.path.exists(path):
        return []
    try:
        rows = json.load(open(path)).get("events", [])
    except Exception as e:
        log("  extra.json unreadable:", e); return []
    out = []
    horizon = dt.datetime.now(TZ) + dt.timedelta(days=days)
    for r in rows:
        start = parse_dt(r.get("start"))
        if not start or start > horizon or start < dt.datetime.now(TZ) - dt.timedelta(days=1):
            continue
        v = venue_lookup(r.get("venue")) or {}
        address = r.get("address") or (v.get("address") if v else None)
        if address and v and "Columbia" not in address and "Jefferson" not in address:
            address = f"{address}, Columbia, MO"
        out.append(make_event("flyer", r.get("sourceName") or "Posted from a flyer", r.get("id") or r["title"], r["title"],
                              start, parse_dt(r.get("end")), all_day=bool(r.get("allDay")), time_tbd=bool(r.get("timeTBD")),
                              venue=v.get("name") or r.get("venue"), address=address,
                              lat=r.get("lat") or v.get("lat"), lng=r.get("lng") or v.get("lng"),
                              url=r.get("link") or v.get("website"), phone=r.get("phone") or v.get("phone"),
                              price=r.get("price"), category=r.get("category") or "community",
                              image=r.get("imageUrl"), description=r.get("description"), organizer=r.get("organizer")))
        if out[-1] and r.get("categories"):
            cats = [c for c in r["categories"] if c in dict(CATEGORY_RULES) or c in ("community", "campus")]
            out[-1]["categories"] = list(dict.fromkeys([out[-1]["category"]] + cats))
    return out


# ----------------------------------------------------------------- arts venues (Oct 2026 batch)
# Each reads the venue's own public listing. Squarespace sites expose ?format=json; others are noted inline.

def _ms(ts):
    return dt.datetime.fromtimestamp(ts / 1000, TZ) if ts else None

SQUARESPACE_SITES = {
    # key -> (display name, events JSON url, default venue, default address, default category)
    "mosy": ("The Missouri Symphony", "https://www.themosy.org/calendar?format=json", "Missouri Theatre", "203 S 9th St, Columbia, MO 65201", "music"),
    "cec": ("Columbia Entertainment Company", "https://www.cectheatre.org/events?format=json", "Columbia Entertainment Company", "1800 Nelwood Dr, Columbia, MO 65202", "arts"),
}
def src_squarespace(days):
    out = []
    horizon = dt.datetime.now(TZ) + dt.timedelta(days=days)
    for key, (name, url, venue_default, address_default, cat) in SQUARESPACE_SITES.items():
        try:
            js = get(url, headers={"User-Agent": BROWSER_UA}).json()
        except Exception as e:
            log("  squarespace", key, "failed:", e); continue
        base = url.split("/")[0] + "//" + url.split("/")[2]
        for it in js.get("upcoming", []):
            start, end = _ms(it.get("startDate")), _ms(it.get("endDate"))
            if not start or start > horizon:
                continue
            title = clean_title(html.unescape(it.get("title") or ""))
            desc = strip_html(it.get("excerpt") or it.get("body") or "", 600)
            # a theatre run is one entry spanning weeks: keep opening night, note the closing date
            if end and (end - start).days >= 1:
                closing = end
                end = start.replace(hour=end.hour, minute=end.minute)
                if end <= start:
                    end = start + dt.timedelta(hours=2, minutes=30)
                desc = f"Runs through {closing:%A, %B %-d}. " + desc
            loc = it.get("location") or {}
            venue = (loc.get("addressTitle") or venue_default).strip()
            addr = ", ".join(x for x in (loc.get("addressLine1"), loc.get("addressLine2")) if x) or address_default
            lat, lng = loc.get("markerLat"), loc.get("markerLng")
            if not lat or abs(lat - DOWNTOWN[0]) > 1 or abs(lng - DOWNTOWN[1]) > 1:   # Squarespace often leaves a NYC default pin
                lat = lng = None
            out.append(make_event(key, name, it.get("id") or it.get("urlId") or title, title, start, end,
                                  venue=venue, address=addr, lat=lat, lng=lng, url=base + (it.get("fullUrl") or ""),
                                  category=infer_category(title, desc, cat), image=it.get("assetUrl"),
                                  description=desc, organizer=name))
    return out

def src_ragtag(days):
    """Ragtag Cinema showtimes: the JSON its FullCalendar loads (every showtime ever, so filter by date)."""
    try:
        rows = json.loads(S.post("https://ragtagcinema.org/wp-admin/admin-ajax.php", data={"action": "calendar_events"},
                                 headers={"User-Agent": BROWSER_UA}, timeout=30).text)
    except Exception as e:
        log("  ragtag failed:", e); return []
    now = dt.datetime.now(TZ)
    horizon = now + dt.timedelta(days=days)
    out = []
    for r in rows:
        start = parse_dt((r.get("start") or "").replace(" ", "T"))
        end = parse_dt((r.get("end") or "").replace(" ", "T"))
        if not start or not (now - dt.timedelta(hours=2) <= start <= horizon):
            continue
        title = clean_title(html.unescape(r.get("title") or ""))
        out.append(make_event("ragtag", "Ragtag Cinema", f"{r.get('url')}:{start:%Y%m%d%H%M}", title, start, end,
                              venue="Ragtag Cinema", address="10 Hitt St, Columbia, MO 65201", lat=38.95124, lng=-92.32539,
                              url=r.get("url"), category="arts",
                              description="Film screening at Ragtag Cinema, Columbia's independent movie theater.",
                              organizer="Ragtag Cinema"))
    return out

def src_stephens(days):
    """Stephens College performing arts (Macklanburg Playhouse, Warehouse Theatre) from its Localist calendar."""
    out = []
    try:
        js = get("https://calendar.stephens.edu/api/2/events", params={"days": min(days, 365), "pp": 100, "type": 53310692394891}).json()
    except Exception as e:
        log("  stephens failed:", e); return []
    for wrap in js.get("events", []):
        ev = wrap.get("event", {})
        geo = ev.get("geo") or {}
        for inst in ev.get("event_instances", []):
            i = inst.get("event_instance", {})
            start, end = parse_dt(i.get("start")), parse_dt(i.get("end"))
            if not start:
                continue
            out.append(make_event("stephens", "Stephens College Performing Arts", i.get("id"), ev.get("title"), start, end,
                                  all_day=bool(i.get("all_day")), venue=ev.get("location_name"), address=ev.get("address"),
                                  lat=float(geo["latitude"]) if geo.get("latitude") else None,
                                  lng=float(geo["longitude"]) if geo.get("longitude") else None,
                                  url=ev.get("localist_url"), ticket_url=ev.get("ticket_url"), price=ev.get("ticket_cost"),
                                  category="arts", image=ev.get("photo_url"), description=ev.get("description_text") or ev.get("description"),
                                  organizer="Stephens College Conservatory for the Performing Arts"))
    return out

def src_talkinghorse(days):
    """Talking Horse Productions: the listings JSON embedded in its TicketLeap page."""
    try:
        page = get("https://events.ticketleap.com/events/talkinghorse", headers={"User-Agent": BROWSER_UA}).text
    except Exception as e:
        log("  talkinghorse failed:", e); return []
    i = page.find('[{"type":"listing"')
    if i < 0:
        return []
    depth, j = 0, i
    for j in range(i, len(page)):
        depth += page[j] == "["
        depth -= page[j] == "]"
        if depth == 0:
            break
    try:
        rows = json.loads(page[i:j + 1])
    except ValueError:
        return []
    now, out = dt.datetime.now(TZ), []
    for r in rows:
        title = clean_title(r.get("listing_title") or "")
        if not title or re.search(r"flex pass|cancel+ed|gift card|season ticket", title, re.I):
            continue
        start, end = parse_dt((r.get("event_start") or "").replace(" ", "T")), parse_dt((r.get("event_end") or "").replace(" ", "T"))
        if not start or start < now - dt.timedelta(hours=3) or start > now + dt.timedelta(days=days):
            continue
        if end and (end - start).days >= 1:
            end = None
        out.append(make_event("talkinghorse", "Talking Horse Productions", r.get("event_id") or title, title, start, end,
                              venue="Talking Horse Productions", address="210 St James St, Suite B, Columbia, MO 65201",
                              url="https://events.ticketleap.com/events/" + (r.get("listing_slug") or "talkinghorse"),
                              ticket_url="https://events.ticketleap.com/events/" + (r.get("listing_slug") or "talkinghorse"),
                              price=r.get("min_price_fmt"), category="arts",
                              image=("https:" + r["image"]) if (r.get("image") or "").startswith("//") else r.get("image"),
                              organizer="Talking Horse Productions"))
    return out

def src_mizzouarts(days):
    """Mizzou Arts / University Concert Series: WordPress 'event' posts with ACF performance dates."""
    try:
        rows = get("https://mizzouarts.missouri.edu/wp-json/wp/v2/event", params={"per_page": 100, "_fields": "id,title,link,acf"}).json()
    except Exception as e:
        log("  mizzouarts failed:", e); return []
    now, out = dt.datetime.now(TZ), []
    for r in rows:
        acf = r.get("acf") or {}
        title = clean_title(html.unescape((r.get("title") or {}).get("rendered") or ""))
        for n, d in enumerate(acf.get("dates") or []):
            when = f"{d.get('date', '')} {d.get('time', '')}".strip().replace(".", "")
            start = None
            for fmt in ("%b %d, %Y %I:%M %p", "%B %d, %Y %I:%M %p", "%b %d, %Y %I %p", "%b %d, %Y"):
                try:
                    start = dt.datetime.strptime(re.sub(r"\bSept\b", "Sep", when), fmt).replace(tzinfo=TZ)
                    break
                except ValueError:
                    continue
            if not start or not (now - dt.timedelta(hours=3) <= start <= now + dt.timedelta(days=days)):
                continue
            venue = (d.get("location") or "").strip() or "Missouri Theatre"
            host = (acf.get("host") or "").strip() or "University Concert Series"
            out.append(make_event("mizzouarts", "Mizzou Arts · University Concert Series", f"{r['id']}:{n}", title, start,
                                  time_tbd=not d.get("time"), venue=venue, url=r.get("link"), ticket_url=d.get("ticket_link") or None,
                                  category=infer_category(title, "", "music"), organizer=host))
    return out

WAS_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
def src_wealwaysswing(days):
    """We Always Swing Jazz Series: the season page (one table per show; venue on each event page)."""
    now = dt.datetime.now(TZ)
    season = f"{now.year}-{now.year + 1}" if now.month >= 7 else f"{now.year - 1}-{now.year}"
    base = "https://www.wealwaysswing.org/season/" + season + "/"
    try:
        page = get(base + "season.php", headers={"User-Agent": BROWSER_UA}).text
    except Exception as e:
        log("  wealwaysswing failed:", e); return []
    times_by_href = {href: t for _, t, href, _ in re.findall(r"<b>\s*([^<]*\d{4})\s*<br\s*/?>\s*([^<]*)</b>.*?href=['\"]?(event\.php\?id=\d+)['\"]?[^>]*>([^<]+)</a>", page, re.S | re.I)}
    shows = re.findall(r'HREF="[^"]*?(event\.php\?id=\d+)"\s+title="(\d{1,2})/(\d{1,2})/(\d{4})\s*(?:&mdash;|—|-)\s*([^"]+)"', page, re.I)
    out, seen = [], set()
    for href, mo, dd, yy, title in shows:
        if href in seen:
            continue
        seen.add(href)
        day = dt.date(int(yy), int(mo), int(dd))
        if not (now.date() - dt.timedelta(days=1) <= day <= (now + dt.timedelta(days=days)).date()):
            continue
        times = [t.strip() for t in times_by_href.get(href, "").split("|") if t.strip()]
        detail = ""
        try:
            detail = cached_page(base + href) or ""
        except Exception:
            pass
        dl = strip_html(detail, 4000)
        venue, address = "We Always Swing Jazz Series", None
        if re.search(r"murry", dl, re.I):
            venue, address = "Murry's", "3107 Green Meadows Way, Columbia, MO 65203"
        elif re.search(r"whitmore", dl, re.I):
            venue, address = "Whitmore Recital Hall", "Sinquefield Music Center, Columbia, MO 65211"
        elif re.search(r"missouri theatre", dl, re.I):
            venue, address = "Missouri Theatre", "203 S 9th St, Columbia, MO 65201"
        elif re.search(r"tokyo club", dl, re.I):
            venue, address = "The Tokyo Club", "709 Fay St, Columbia, MO 65201"
        for t in times or [""]:
            tm = re.match(r"(\d{1,2})(?::(\d{2}))?", t)
            hour = int(tm.group(1)) if tm else 19
            hour = hour + 12 if hour < 12 else hour   # the season page lists afternoon/evening hours without am/pm
            start = dt.datetime(day.year, day.month, day.day, hour, int(tm.group(2) or 0) if tm else 0, tzinfo=TZ)
            out.append(make_event("wealwaysswing", "We Always Swing Jazz Series", f"{href}:{start:%H%M}", html.unescape(title).strip(), start,
                                  start + dt.timedelta(hours=2), time_tbd=not tm, venue=venue, address=address,
                                  url=base + href, category="music", description=strip_html(detail, 600) if detail else None,
                                  organizer="We Always Swing Jazz Series"))
    return out

def src_lyceum(days):
    """Arrow Rock Lyceum Theatre: PatronTicket (Salesforce) public ticket app, fetchEvents remote call."""
    try:
        page = get("https://lyceumtheatre.my.salesforce-sites.com/ticket/", headers={"User-Agent": BROWSER_UA}).text
        cfg = json.loads(re.search(r'\{"name":"fetchEvents"[^{}]*\}', page).group(0))
        vid = re.search(r'"vid":"([^"]+)"', page).group(1)
        body = {"action": "PatronTicket.Controller_PublicTicketApp", "method": "fetchEvents", "data": ["", "", "", ""], "type": "rpc", "tid": 2,
                "ctx": {"csrf": cfg.get("csrf"), "vid": vid, "ns": cfg.get("ns", "PatronTicket"), "ver": cfg.get("ver", 51), "authorization": cfg.get("authorization")}}
        r = S.post("https://lyceumtheatre.my.salesforce-sites.com/ticket/apexremote", json=body, timeout=30,
                   headers={"User-Agent": BROWSER_UA, "X-User-Agent": "Visualforce-Remoting", "Referer": "https://lyceumtheatre.my.salesforce-sites.com/ticket/"})
        events = r.json()[0].get("result") or []
    except Exception as e:
        log("  lyceum failed:", e); return []
    now, out = dt.datetime.now(TZ), []
    for e in events if isinstance(events, list) else []:
        for inst in e.get("instances", []):
            start = _ms((inst.get("formattedDates") or {}).get("ISO8601"))
            if not start or not (now - dt.timedelta(hours=3) <= start <= now + dt.timedelta(days=days)):
                continue
            out.append(make_event("lyceum", "Arrow Rock Lyceum Theatre", inst.get("id") or f"{e.get('id')}:{start}", e.get("name"), start,
                                  start + dt.timedelta(hours=2, minutes=30), venue="Arrow Rock Lyceum Theatre",
                                  address="114 High St, Arrow Rock, MO 65320", lat=39.07108, lng=-92.94358,
                                  url="https://lyceumtheatre.org/", ticket_url="https://lyceumtheatre.my.salesforce-sites.com/ticket/" + (inst.get("purchaseUrl") or ""),
                                  category="arts", image=e.get("largeImagePath") or e.get("smallImagePath"),
                                  description=strip_html(e.get("description") or "", 600) + " About an hour's drive from Columbia, in historic Arrow Rock.",
                                  organizer="Arrow Rock Lyceum Theatre"))
    return out

CAAM_DATE = re.compile(r"^(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2}), (\d{4})\s*(?:\|\s*(.*))?$")
def src_caam(days):
    """Choral Arts Alliance of Missouri: concerts page (WordPress). One concert per paragraph: the first bold
    line is the title, the next bold lines say who sings, and 'Month D, YYYY | time | venue' lines are performances."""
    try:
        page = get("https://www.choralartsallianceofmissouri.org/wp-json/wp/v2/pages", params={"slug": "caam-concerts", "_fields": "content,link"}).json()[0]
    except Exception as e:
        log("  caam failed:", e); return []
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    nice = lambda t: re.sub(r"[A-Za-z][A-Za-z'’]*", lambda m: m.group(0).capitalize() if m.group(0).isupper() else m.group(0), t).strip()
    text_of = lambda x: html.unescape(re.sub(r"<[^>]+>", "", x)).strip()
    now, out = dt.datetime.now(TZ), []
    for para in re.findall(r"<p[^>]*>(.*?)</p>", page["content"]["rendered"], re.S):
        para = para.replace("</strong><strong>", "</strong><br /><strong>")
        lines = [text_of(l) for l in re.split(r"<br\s*/?>", para)]
        dated = [l for l in lines if CAAM_DATE.match(l) and "|" in l]
        if not dated:
            continue
        strongs = [text_of(x) for x in re.findall(r"<strong>(.*?)</strong>", para, re.S)]
        strongs = [x for x in strongs if x and not CAAM_DATE.match(x)]
        if not strongs:
            continue
        title = nice(strongs[0])
        sub = [x for x in strongs[1:3] if not re.search(r"\$|ticket|free", x, re.I)]
        for line in dated:
            m = CAAM_DATE.match(line)
            rest = [x.strip() for x in (m.group(4) or "").split("|")]
            tm = re.search(r"(\d{1,2})(?::(\d{2}))?(?:\s*-\s*\d{1,2}(?::\d{2})?)?\s*([ap])\.?\s*m", rest[0] if rest else "", re.I)
            hour = (int(tm.group(1)) % 12 + (12 if tm.group(3).lower() == "p" else 0)) if tm else 19
            start = dt.datetime(int(m.group(3)), months.index(m.group(1)) + 1, int(m.group(2)), hour, int(tm.group(2) or 0) if tm else 0, tzinfo=TZ)
            if not (now - dt.timedelta(hours=3) <= start <= now + dt.timedelta(days=days)):
                continue
            where = rest[1] if len(rest) > 1 and rest[1] and not re.search(r"\bTBA\b", rest[1], re.I) else None
            if where and re.search(r"Jefferson City|Boonville|Kansas|St\. Louis", where):
                continue
            venue = where.split(",")[0].strip() if where else None
            out.append(make_event("caam", "Choral Arts Alliance of Missouri", f"{title}:{start:%Y%m%d%H%M}", title, start, start + dt.timedelta(hours=2),
                                  time_tbd=not tm, venue=venue, address=where, url=page.get("link"), category="music",
                                  description=" · ".join(sub) or None, organizer="Choral Arts Alliance of Missouri"))
    return out

# ----------------------------------------------------------------- 2026-11 sources
TOCKIFY_CALS = {
    # key -> (calname, display name, default venue, default address, default category)
    # The District (downtown CID) community calendar: bars, shops, galleries, trivia, live music downtown.
    "district": ("the.district.cid", "The District", None, None, "community"),
    "artleague": ("columbiaartleague", "Columbia Art League", "Columbia Art League", "207 S 9th St, Columbia, MO 65201", "arts"),
}
def src_tockify(days):
    out = []
    now = int(time.time() * 1000)
    for key, (cal, name, venue_default, address_default, cat) in TOCKIFY_CALS.items():
        try:
            js = get("https://tockify.com/api/ngevent", params={"calname": cal, "max": 500, "startms": now - 3 * 3600 * 1000,
                                                                "endms": now + days * 86400 * 1000}).json()
        except Exception as e:
            log("  tockify", key, "failed:", e); continue
        for e in js.get("events", []):
            c = e.get("content") or {}
            if (e.get("status") or {}).get("name") == "cancelled":
                continue
            title = (c.get("summary") or {}).get("text") or ""
            desc = (c.get("description") or {}).get("text") or ""
            if CHAMBER_SKIP.search(title):
                continue   # board and committee meetings
            w = e.get("when") or {}
            start = _ms((w.get("start") or {}).get("millis"))
            end = _ms((w.get("end") or {}).get("millis"))
            all_day = bool(w.get("allDay"))
            if all_day and end and (end - start).days > 4:
                continue   # month-long exhibits and contests: not something to pin on a day
            loc = c.get("location") or {}
            venue = (c.get("place") or "").strip() or venue_default
            address = (c.get("address") or "").strip() or (loc.get("c_street") and f"{loc['c_street']}, Columbia, MO") or address_default
            if address and loc.get("name") and address.startswith(loc["name"] + ", ") and not re.match(r"\d+ ", loc["name"]):
                address = address[len(loc["name"]) + 2:]   # "RC18, 605 Elm St": a room code in front of the street
            lat, lng = loc.get("latitude"), loc.get("longitude")
            if not lat or haversine_km((lat, lng), DOWNTOWN) > 40:
                lat = lng = None
            img = None
            sets = c.get("imageSets") or []
            if c.get("imageIdNg") and sets:
                img = f"https://d3fd4e4oyqldw5.cloudfront.net/{sets[0].get('ownerId')}/{c['imageIdNg']}/scaled_1152.jpg"
            eid = e.get("eid") or {}
            title = re.sub(r"\s*@\s*[^@]{2,40}$", "", title).strip() or title   # "Trivia @Cafe Berlin": venue is its own field
            out.append(make_event(key, name, f"{eid.get('uid')}:{eid.get('tid')}", title, start, end, all_day=all_day,
                                  venue=venue, address=address, lat=lat, lng=lng,
                                  url=f"https://tockify.com/{cal}/detail/{eid.get('uid')}/{eid.get('tid')}",
                                  category=infer_category(title, desc, cat), image=img, description=desc, organizer=name))
    return out

def src_ccis(days):
    """Columbia College portal (Pathify): public events plus home games on campus."""
    out, url = [], "https://myportal.ccis.edu/api/v2/events/unauthenticated/?limit=50"
    horizon = dt.datetime.now(TZ) + dt.timedelta(days=days)
    for _ in range(8):
        try:
            js = get(url).json()
        except Exception as e:
            log("  ccis failed:", e); break
        stop = False
        for e in js.get("results", []):
            start, end = parse_dt(e.get("start_date")), parse_dt(e.get("end_date"))
            if not start:
                continue
            if start > horizon:
                stop = True; continue
            cal = (e.get("calendar") or {}).get("name", "")
            loc = (e.get("location") or "").strip(" ,")
            title = clean_title(e.get("title") or "")
            if cal == "Athletics":
                if "Columbia, MO" not in loc:
                    continue   # away games
                venue = "Southwell Complex" if "Southwell" in loc else "Columbia College"
                cat = "sports"
            else:
                venue = loc.split(",")[0].split(" - ")[0].strip() or "Columbia College"
                if venue in ("Columbia College", "Lee Room"):
                    venue = "Columbia College" if venue == "Columbia College" else f"{venue}, Columbia College"
                cat = infer_category(title, e.get("description") or "", "community")
            lat, lng = e.get("latitude"), e.get("longitude")
            lat = float(lat) if lat and float(lat) else None
            lng = float(lng) if lat and lng else None
            out.append(make_event("ccis", "Columbia College", e.get("id"), title, start, end, all_day=bool(e.get("all_day")),
                                  venue=venue, address="1001 Rogers St, Columbia, MO 65216", lat=lat, lng=lng,
                                  url=f"https://myportal.ccis.edu/events/{e.get('id')}", ticket_url=e.get("ticket_url") or None,
                                  category=cat, image=e.get("effective_banner_picture_url"),
                                  description=e.get("description"), organizer="Columbia College"))
        url = js.get("next")
        if stop or not url:
            break
    return out

def src_macaronikid(days):
    """Macaroni Kid Columbia: family events, from the JSON the events page embeds. The library's own
    events come from src_dbrl, so they are skipped here; events with no place can't go on the map."""
    try:
        h = get("https://columbiamo.macaronikid.com/events").text
        js = json.loads(re.search(r'<script type="application/json" id="mk-list-data">(.*?)</script>', h, re.S).group(1))
    except Exception as e:
        log("  macaronikid failed:", e); return []
    out = []
    horizon = dt.datetime.now(TZ) + dt.timedelta(days=days)
    for e in js.get("events", []):
        orgs = " ".join(e.get("orgs") or [e.get("org") or ""])
        if "Daniel Boone" in orgs or not (e.get("place") or "").strip():
            continue
        try:
            start = dt.datetime.strptime(e["utcFrom"], "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc).astimezone(TZ)
            end = dt.datetime.strptime(e["utcTo"], "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc).astimezone(TZ) if e.get("utcTo") else None
        except Exception:
            continue
        if start > horizon or (end and (end - start).days > 2):
            continue   # "registration open" style ranges
        place = e["place"].strip()
        venue, address = (place, None) if not re.match(r"\d", place) else (None, place)
        if "," in place and not re.match(r"\d", place):
            venue, address = place.split(",", 1)[0].strip(), place.split(",", 1)[1].strip()
        title = html.unescape(e.get("title") or "")
        desc = html.unescape(e.get("desc") or "")
        # No end and a start at midnight or late at night: a placeholder time, not a real one
        # ("Christmas Party with Santa!", a LEGO family party, was entered as 11:00 pm)
        tbd = not e.get("allDay") and (end is None or end == start) and (start.hour == 0 and start.minute == 0 or start.hour >= 22)
        if tbd:
            end = None
        out.append(make_event("macaronikid", "Macaroni Kid", e.get("id"), title, start, end, all_day=bool(e.get("allDay")), time_tbd=tbd,
                              venue=venue, address=address, url=f"https://columbiamo.macaronikid.com/events/{e.get('id')}",
                              category=infer_category(title, desc, "family"), image=e.get("image"),
                              description=desc, organizer=(e.get("orgs") or [None])[0]))
    return out

def src_comotickets(days):
    out, seen = [], set()
    horizon = dt.datetime.now(TZ) + dt.timedelta(days=days)
    for page in ("https://www.comotickets.com/events", "https://www.comotickets.com/events?page=2"):
        try:
            evs = ld_events(get(page).text)
        except Exception as e:
            log("  comotickets", page, "failed:", e); continue
        for x in evs:
            start, end = parse_dt(x.get("startDate")), parse_dt(x.get("endDate"))
            title = html.unescape(x.get("name") or "")
            if not start or start > horizon or (title, start) in seen or "Online" in str(x.get("eventAttendanceMode")):
                continue
            seen.add((title, start))
            loc = x.get("location") or {}
            addr = loc.get("address") if isinstance(loc.get("address"), str) else (loc.get("address") or {}).get("streetAddress")
            venue = loc.get("name")
            if venue and addr and venue.split(",")[0] in addr:
                venue = None   # the "name" is just the street address
            offers = x.get("offers") or {}
            if isinstance(offers, list):
                offers = offers[0] if offers else {}
            price = f"${offers['price']}" if offers.get("price") not in (None, "", "0", 0, "0.0") else None
            org = x.get("organizer") or {}
            img = x.get("image")
            if isinstance(img, list):
                img = img[0] if img else None
            out.append(make_event("comotickets", "COMO Tickets", f"{x.get('url') or title}:{start:%Y%m%d%H%M}", title, start, end,
                                  venue=venue, address=addr, url=x.get("url"), ticket_url=x.get("url"), price=price,
                                  category=infer_category(title, x.get("description") or "", "community"), image=img,
                                  description=x.get("description"), organizer=org.get("name") if isinstance(org, dict) else None))
    return out

CHAMBER_SKIP = re.compile(r"\b(committee|board|meeting|members? only|orientation|chamber 101)\b", re.I)
def src_chamber(days):
    """Columbia Chamber of Commerce (GrowthZone XML): only events marked Public, not member-only ones."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(get("https://business.comochamber.com/api/events").content)
    except Exception as e:
        log("  chamber failed:", e); return []
    out = []
    now = dt.datetime.now(TZ)
    for e in root:
        flags = (e.findtext("VisibilityFlags") or "").split()
        name = html.unescape(e.findtext("Name") or "")
        if "Public" not in flags or "MemberOnly" in flags or (e.findtext("Status") or "") != "APPROVED" or CHAMBER_SKIP.search(name):
            continue
        start = parse_dt(e.findtext("StartDate"))
        end = parse_dt(e.findtext("EndDate"))
        if not start or not (now - dt.timedelta(hours=3) <= start <= now + dt.timedelta(days=days)):
            continue
        # LocationDesc is "Venue; street; city" as HTML lines
        parts = [x.strip() for x in strip_html(html.unescape((e.findtext("LocationDesc") or "").replace("<br", ";<br")), 300).split(";")]
        parts = [x for x in parts if x and not x.endswith(":")]
        venue = parts[0] if parts and not re.match(r"\d", parts[0]) else None
        if venue and ":" in venue:
            venue = venue.rsplit(":", 1)[1].strip(" ;") or None   # "The project will take place at: The Food Bank"
        street = e.findtext("MapAddr1") or next((x for x in parts if re.match(r"\d", x)), None)
        addr = f"{street}, {e.findtext('MapCity') or 'Columbia'}, {e.findtext('MapState') or 'MO'}" if street and "," not in street else street
        out.append(make_event("chamber", "Columbia Chamber of Commerce", e.findtext("EventID"), name, start, end,
                              all_day=(e.findtext("IsAllDayEvent") == "true"), venue=venue, address=addr,
                              url=f"https://business.comochamber.com/events/details/{e.findtext('Slug')}-{e.findtext('EventID')}",
                              category=infer_category(name, "", "community"),
                              description=html.unescape(e.findtext("Description") or ""), organizer="Columbia Chamber of Commerce"))
    return out

RUN_SKIP = re.compile(r"\b(virtual|partner portal|club challenge|training group|miles club)\b", re.I)
def src_runsignup(days):
    """Races in and around Columbia from RunSignup's public API (no virtual races or sign-up portals)."""
    today = dt.datetime.now(TZ).date()
    try:
        js = get("https://runsignup.com/Rest/races", params={
            "format": "json", "zipcode": "65201", "radius": "16", "events": "T", "results_per_page": "100",
            "start_date": today.isoformat(), "end_date": (today + dt.timedelta(days=days)).isoformat()}).json()
    except Exception as e:
        log("  runsignup failed:", e); return []
    out = []
    now = dt.datetime.now(TZ)
    for r in js.get("races", []):
        r = r.get("race") or {}
        a = r.get("address") or {}
        if r.get("is_private_race") == "T" or RUN_SKIP.search(r.get("name") or "") or "virtual" in (a.get("street") or "").lower():
            continue
        evs = [ev for ev in r.get("events", []) if ev.get("event_type") != "virtual_race" and ev.get("start_time")]
        starts = []
        for ev in evs:
            try:
                starts.append(dt.datetime.strptime(ev["start_time"], "%m/%d/%Y %H:%M").replace(tzinfo=TZ))
            except Exception:
                pass
        starts = sorted(x for x in starts if now - dt.timedelta(hours=3) <= x <= now + dt.timedelta(days=days))
        if not starts:
            continue
        addr = ", ".join(x for x in (a.get("street"), a.get("city"), a.get("state")) if x)
        desc = strip_html(html.unescape(r.get("description") or ""), 600)
        out.append(make_event("runsignup", "RunSignup", r.get("race_id"), r.get("name"), starts[0], starts[0] + dt.timedelta(hours=2),
                              venue=None, address=addr, url=r.get("url"), ticket_url=r.get("url"), category=infer_category(r.get("name") or "", desc, "sports"),
                              image=r.get("logo_url"), description=desc, organizer=r.get("name")))
    return out

# Columbia Public Schools (Finalsite calendars): only the public arts nights, plays, concerts, show choir.
# calendar id -> (school, venue shown, address, lat, lng). Battle and Douglass post no arts dates (Nov 2026).
CPS_CALS = {
    49: ("Rock Bridge High School", "Rock Bridge High School Performing Arts Center", "4303 S Providence Rd, Columbia, MO 65203", 38.9017279, -92.337026),
    32: ("Hickman High School", "Hickman High School", "1104 N Providence Rd, Columbia, MO 65203", 38.9627681, -92.3316779),
}
CPS_ARTS = re.compile(r"\b(concert|play|musical|choir|band|orchestra|theat(er|re)|showcase|talent show|recital|percussion|"
                      r"tribute|sweet night of music|show choir)\b", re.I)
CPS_SKIP = re.compile(r"\b(camp|tournament|debate|assembly|meeting|no school|rehearsal|large ensemble festival)\b", re.I)

def src_cps(days):
    """Columbia Public Schools high-school arts calendars (cpsk12.org Finalsite .ics, one per school)."""
    out = []
    now = dt.datetime.now(TZ)
    horizon = now + dt.timedelta(days=days)
    for cid, (school, venue, address, lat, lng) in CPS_CALS.items():
        try:
            text = get("https://www.cpsk12.org/fs/calendar-manager/events.ics", params={"calendar_ids[]": cid}).text
        except Exception as e:
            log("  cps", cid, "failed:", e); continue
        text = re.sub(r"\n[ \t]", "", text.replace("\r\n", "\n"))
        for block in text.split("BEGIN:VEVENT")[1:]:
            props = {}
            for line in block.split("END:VEVENT")[0].split("\n"):
                if ":" in line:
                    head, val = line.split(":", 1)
                    parts = head.split(";")
                    props.setdefault(parts[0], []).append((dict(p.split("=", 1) for p in parts[1:] if "=" in p), val))
            summary = _ics_unescape(props.get("SUMMARY", [({}, "")])[0][1])
            if not summary or not CPS_ARTS.search(summary) or CPS_SKIP.search(summary) or "DTSTART" not in props:
                continue
            try:
                start, all_day = _ics_datetime(*props["DTSTART"][0])
            except Exception:
                continue
            if start.tzinfo:
                start = start.astimezone(TZ)
            if start < now - dt.timedelta(hours=3) or start > horizon:
                continue
            title = re.sub(r"(?i)^(play|musical):\s*", "", summary).strip()
            if not re.search(r"(?i)rock bridge|hickman|rbhs|cps", title):
                title = f"{title} ({school})"
            uid = props.get("UID", [({}, summary)])[0][1].strip()
            ev = make_event("cps", "Columbia Public Schools", f"{uid}:{start:%Y%m%d%H%M}", title, start,
                            start + dt.timedelta(hours=2) if not all_day else None, time_tbd=all_day,
                            venue=venue, address=address, lat=lat, lng=lng, url="https://www.cpsk12.org/calendar",
                            category="arts" if re.search(r"(?i)play|musical|theat|talent", summary) else "music",
                            description=f"{school} student performance. Open to the public.", organizer=school)
            if ev:
                ev["audience"] = sorted(set(ev["audience"]) | {"family"})
                out.append(ev)
    return out


def src_weekly(days):
    """feed/weekly.json: repeating nights at places with no calendar online (trivia, open mics, comedy),
    listed for the next 6 weeks. Each row: weekday (0 = Monday), optional nth week of the month, time, hours."""
    path = os.path.join(HERE, "weekly.json")
    try:
        rows = json.load(open(path)).get("nights", [])
    except Exception as e:
        log("  weekly.json unreadable:", e); return []
    today = dt.datetime.now(TZ).date()
    last = today + dt.timedelta(days=min(days, 42))
    out = []
    for r in rows:
        try:
            hh, mm = (int(x) for x in r["time"].split(":"))
            wd = int(r["weekday"])
        except Exception:
            log("  weekly.json: bad row", r.get("id")); continue
        d = today + dt.timedelta(days=(wd - today.weekday()) % 7)
        while d <= last:
            nth_ok = not r.get("nth") or (d.day - 1) // 7 + 1 == int(r["nth"])
            if nth_ok and d.isoformat() not in (r.get("skip") or []):
                start = dt.datetime.combine(d, dt.time(hh, mm), TZ)
                ev = make_event("weekly", r.get("venue") or "Weekly night", f"{r['id']}|{d}", r["title"], start,
                                start + dt.timedelta(hours=float(r.get("hours") or 2)),
                                venue=r.get("venue"), address=r.get("address"), lat=r.get("lat"), lng=r.get("lng"),
                                url=r.get("link"), price=r.get("price"), category=r.get("category") or "community",
                                description=r.get("description"), organizer=r.get("venue"))
                if ev:
                    if r.get("categories"):
                        ev["categories"] = r["categories"][:4]
                    out.append(ev)
            d += dt.timedelta(days=7)
    return out


# ---------- Instagram-only venues (Meta Business Discovery API) ----------
# Some places post their nights only on Instagram. Meta's Business Discovery API lets our own business account
# (@como.event, linked to the CoMo Events Facebook Page) read another business account's public posts. The
# token lives in the IG_TOKEN secret (a never-expiring Page token from scripts/instagram_token_setup.sh, Meta app
# "CoMo Events Feed" 1861177014910128). It is sent in a header, never in a URL, so it cannot end up in a log.
# Captions rarely name the event, so each row says how to title a night; days come from words like "tonight" or
# "this Saturday" read against the post date, the time from "doors at 8", and "closed" posts cancel that day.
IG_USER_ID = "17841421971247090"   # @como.event
IG_CACHE_PATH = os.path.join(HERE, "cache", "instagram.json")   # last posts per account (public captions)
IG_EVERY_HOURS = 3     # Meta allows ~200 calls an hour: read each account every 3 hours, reuse the cache between
IG_CLOSED = {}   # venue name (lower) -> dates an account said it is closed; main() drops other listings there
INSTAGRAM_PATH = os.path.join(HERE, "instagram.json")
_IG_DAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_IG_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def ig_nights(caption, posted):
    """Which nights a caption is about, read against the post's local time.
    Returns (open dates, closed dates, (hour, minute) or None). "Closed today, come back Friday" closes only today:
    a day counts as closed when it is named within a few words after "closed"."""
    t = (caption or "").lower()
    closed = set()
    for m in re.finditer(r"\bclosed\b(?! (?:party|event|set))", t):
        near = t[m.end():m.end() + 22]
        cd, _, _ = ig_nights(near, posted) if near.strip() else ([], set(), None)
        closed.update(cd or [posted.date()])
        t = t[:m.start()] + " " * (m.end() + 22 - m.start()) + t[m.end() + 22:]   # do not read those days again
    t = t.strip()
    day = posted.date()            # a "tonight" posted at 3 AM means the coming evening: same date
    dates = set()
    if re.search(r"\btonigh?t+\b|\btoday\b|\btonite\b", t):
        dates.add(day)
    explicit = re.search(r"\b\d{1,2}/\d{1,2}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?\b", t)
    for m in ([] if explicit else re.finditer(r"\b(?:(this|next)\s+)?(mon|tues|wednes|thurs|fri|satur|sun)day(?:s)?\b", t)):
        wd = _IG_DAYS[m.group(2) + "day"]
        d = day + dt.timedelta(days=(wd - day.weekday()) % 7)
        if m.group(1) == "next" and (d - day).days < 2:
            d += dt.timedelta(days=7)
        dates.add(d)
    if re.search(r"\bthis weekend\b", t):
        for wd in (4, 5):
            dates.add(day + dt.timedelta(days=(wd - day.weekday()) % 7))
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})\b", t):
        mo, dd = int(m.group(1)), int(m.group(2))
        try:
            d = dt.date(day.year + (1 if mo < day.month - 6 else 0), mo, dd)
            if (d - day).days >= -1: dates.add(d)
        except ValueError:
            pass
    for m in re.finditer(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", t):
        try:
            mo = _IG_MONTHS[m.group(1)]
            d = dt.date(day.year + (1 if mo < day.month - 6 else 0), mo, int(m.group(2)))
            if (d - day).days >= -1: dates.add(d)
        except ValueError:
            pass
    hm = None
    rng = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\s*(?:-|–|—|to)\s*\d{1,2}(?::\d{2})?\s*(am|pm|a\.m\.|p\.m\.)", t)
    if rng:                    # "5–6:30 PM" starts at 5 PM, not 6:30
        h = int(rng.group(1)) % 12
        if not (rng.group(3) or rng.group(4)).startswith("a"):
            h += 12
        return sorted(dates - closed), closed, (h, int(rng.group(2) or 0))
    m = re.search(r"\b(?:doors?(?:\s+open)?|starts?|music|show|party|opens?)\s*(?:at|@|:)?\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", t) \
        or re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(pm|p\.m\.)\b", t)
    if m:
        h = int(m.group(1)) % 12
        if not (m.group(3) or "").startswith("a"):
            h += 12            # nightlife: a bare "8" means 8 PM
        hm = (h, int(m.group(2) or 0))
    return sorted(dates - closed), closed, hm


_IG_GENERIC = re.compile(r"^(?:come (?:party|hang|out|through|see us)|join us|this (?:week|weekend)|we(?:'| a)re (?:open|back|closed)|"
                         r"closed|link in bio|happy\b|thank you|thanks|xoxo|see you|reminder|don'?t miss|new post|"
                         r"(?:general body|gbm|exec(?:utive)? board|officer|committee) meeting|gbm\b|applications? (?:open|due))", re.I)
_IG_CUT = re.compile(r"\s+(?:tonigh?t+|today|tomorrow|this|next|on|at|in|from|@|starting|join)\s.*$", re.I)
_IG_DAYWORDS = re.compile(r"\b(?:tonigh?t+|today|tomorrow|this|next|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)


_IG_NAME = re.compile(r"((?:[A-Z0-9][\w'’&!.-]*\s+){0,5}(?:Christkindlmarkt|Market|Markt|Night|Show|Showcase|Festival|Fest|Party|Gala|"
                      r"Ball|Concert|Recital|Tournament|Expo|Bazaar|Friday|Day|Days|Sessions?|Workshop|Class|Tour|Paws|Trivia|"
                      r"Karaoke|Bingo|Mahjong|Mixer|Social|Brunch|Crawl|Parade|Fair|Celebration|Fundraiser|Screening|Reading|"
                      r"Open Mic|Jam|Hour|Meetup|Run|5K|Lighting|Exhibit|Exhibition|Reception|Yoga|Comedy))\b")
_IG_NAME_WEAK = re.compile(r"^(?:(?:this|next|every|on|our|join|make|celebrate|happy|the)\s+)*"
                           r"(?:mon|tues|wednes|thurs|fri|satur|sun)day$", re.I)


def ig_event_name(caption):
    """A Title Case event name in the caption ("10th Annual Christkindlmarkt", "First Friday", "Santa Paws")."""
    for m in _IG_NAME.finditer(caption or ""):
        name = re.sub(r"^(?:(?:Our|Join|Make|Celebrate|This|Next|Come|Don'?t Miss|The)\s+)+", "", m.group(1)).strip(" .!-")
        words = name.split()
        if not words or _IG_NAME_WEAK.match(name) or len(name) < 4:
            continue
        if len(words) == 1 and name.lower() not in ("christkindlmarkt", "trivia", "karaoke", "bingo", "mahjong", "yoga", "comedy"):
            continue
        return name
    return None


_IG_NOUNS = (r"meetup|meet-up|yoga|comedy|trivia|bingo|karaoke|open mic|workshop|class|market|concert|recital|show|party|"
             r"tasting|screening|fundraiser|festival|social|mixer|brunch|crawl|tournament|showcase|jam|lecture|reading|tour|"
             r"exhibit|exhibition|reception|celebration|gala|dance|night")
_IG_PHRASE = re.compile(r"\b((?:[a-z][a-z'’-]*\s+){1,2}(?:" + _IG_NOUNS + r"))\b")
_IG_FILLER = re.compile(r"^(?:(?:a|an|the|our|your|their|some|this|that|next|every|and|or|for|of|to|with|at|in|on|join|enjoy|"
                        r"us|is|are|be|it|we|you|all|more|great|fun|little|big|first)\s+)+")


def ig_phrase(caption):
    """A plain event phrase when there is no Title Case name: #puppyyoga, "stand-up comedy", "breed meetup"."""
    c = caption or ""
    for tag in re.findall(r"#(\w+)", c):
        m = re.match(r"^([a-z]{3,})(" + _IG_NOUNS.replace(" ", "") + r")$", tag.lower())
        if m:
            return f"{m.group(1)} {m.group(2)}".title()
    for m in _IG_PHRASE.finditer(c.lower()):
        p = _IG_FILLER.sub("", m.group(1)).strip()
        if len(p.split()) >= 2 and not _IG_DAYWORDS.search(p.split()[0]):
            return re.sub(r"(?:^|(?<=[\s-]))([a-z])", lambda x: x.group(1).upper(), p)
    return None


def ig_title(caption, use_name=True):
    """The event's name: a Title Case event name if the caption has one, else a plain event phrase,
    else its first real line, or None when it is just "come party tonight"."""
    named = (ig_event_name(caption) or ig_phrase(caption)) if use_name else ig_phrase(caption)
    if named:
        return named
    for line in (caption or "").split("\n"):
        t = re.sub(r"[#@]\w+", "", line)
        t = re.sub(r"[^\w\s&'’:!?.,/()+-]", " ", t)          # drop emoji
        t = re.sub(r"\s+", " ", t).strip(" -:|.,!")
        if len(re.sub(r"[^A-Za-z]", "", t)) < 4:
            continue
        core = _IG_DAYWORDS.sub("", t).strip(" -:|.,!")
        if len(core) < 5 or _IG_GENERIC.search(core) or _IG_GENERIC.search(t):
            return None
        cut = _IG_CUT.sub("", t).strip(" -:|.,!")
        if len(re.sub(r"[^A-Za-z]", "", cut)) >= 5:
            t = cut
        if _IG_GENERIC.search(t) or len(_IG_DAYWORDS.sub("", t).strip()) < 5:
            return None
        first = re.split(r"(?<=[a-z0-9)])[.!?](?:\s|$)", t)[0].strip()
        if len(re.sub(r"[^A-Za-z]", "", first)) >= 5:
            t = first
        if len(t) > 70:
            t = t[:70].rsplit(" ", 1)[0]
        if t.isupper():
            t = t.title()
        return t
    return None


_IG_NOT_PLACE = re.compile(r"^(?:the )?(?:moment|door|doors|night|noon|midnight|time|least|most|all|once|home|bio|our|my|your|"
                           r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b", re.I)


def ig_place(caption):
    """(venue, address) named in a caption, or None. Known venues and campus buildings first."""
    c = caption or ""
    low = c.lower()
    best = None
    for vname, row in VENUES.items():
        for cand in [vname] + row.get("aliases", []):
            cl = cand.lower()
            if len(cl) >= 6 and re.search(r"(?<!\w)" + re.escape(cl) + r"(?!\w)", low):
                if not best or len(cl) > best[0]:
                    best = (len(cl), vname, row.get("address"))
    if best:
        room = re.search(r"\b([A-Z]?\d{2,4}[A-Z]?)\s+" + re.escape(best[1].split()[0]), c) or \
               re.search(re.escape(best[1].split()[0]) + r"[\w\s]{0,20}?\b(?:room\s*)?([A-Z]?\d{3,4}[A-Z]?)\b", c, re.I)
        venue = best[1] + (f", room {room.group(1)}" if room else "")
        return venue, best[2]
    for rx in (r"📍\s*([^\n#]{3,70})", r"\b(?:location|where|place)\s*[:\-]\s*([^\n#]{3,70})"):
        m = re.search(rx, c, re.I)
        if m:
            place = re.split(r"[.|;!]\s|\s[-–]\s|\s(?:from|on|at)\s\d", m.group(1))[0].strip(" .,!")
            if len(place) >= 3 and not re.match(r"^(?:up to|\$|\d+\s*(?:am|pm))", place, re.I):
                return place, None
    for m in re.finditer(r"\b(?:at|in|@)\s+((?:the\s+)?[A-Z][\w'’&.\-]*(?:\s+(?:of\s+|&\s+)?[A-Z0-9][\w'’&.\-]*){0,5})", c):
        cand = re.split(r"[.|;!]\s", m.group(1))[0].strip(" .,!")
        cand = re.sub(r"\s+(?:Price|Tickets?|Cost|Free|Register|RSVP)\b.*$", "", cand).strip(" .,!")
        if not _IG_NOT_PLACE.search(cand) and not re.match(r"^\d", cand) and len(cand) >= 4:
            return cand, None
    return None


_IG_EVENT = re.compile(r"\b(live (?:music|jazz|band|dj|set|show)|band|dj\b|karaoke|trivia|bingo|open mic|comedy|stand-?up|improv|show\b|concert|"
                       r"performance|performs?|recital|convocation|ensemble|choir|symphony|orchestra|market|bazaar|craft fair|festival|fest\b|"
                       r"party|gala|ball\b|dance\b|tasting|class\b|workshop|lecture|talk\b|panel|tour\b|reading\b|book signing|signing|"
                       r"meet-?up|screening|movie night|film|watch party|game night|yoga|run\b|5k|race\b|tournament|adoption (?:event|day)|"
                       r"photos with santa|santa paws|first friday|exhibit(?:ion)?|opening reception|reception|celebration|fundraiser|benefit|"
                       r"drive\b|mixer|social\b|potluck|friendsgiving|night\b|mahjong|paint|crafts?\b|lighting ceremony|parade|expo)", re.I)
_IG_NOT_EVENT = re.compile(r"\b(thank(?:s| you)|had a blast|last night|that'?s a wrap|recap|throwback|tbt|hours? for|holiday hours|"
                           r"sale\b|deals?\b|% off|merch|shop(?:ping)? (?:local|small|now|online)|order (?:now|online|ahead)|pre-?order|"
                           r"gift cards?|applications?\b|apply\b|registration (?:is )?open|sign-?ups? (?:are )?open|audition|hiring|now hiring|"
                           r"election|vote\b|reservations?|menu\b|now available|available for adoption|up for adoption|adoptable|"
                           r"featured title|recommendations|new arrivals|restock|in stock)\b", re.I)


_IG_NEVER = re.compile(r"\b(sales?\b|deals?\b|% off|merch|gift cards?|(?:vendor |volunteer )?applications?|apply\b|"
                        r"hiring|audition|election|vote\b|submissions?\b|submit\b|deadline|call for (?:art|artists|entries)|shop (?:local|small)|small business saturday|support (?:small|local)|"
                        r"available for adoption|up for adoption|adoptable|angel tree|off the tree|turn (?:it|them) in\b|donations? (?:due|accepted))", re.I)


def ig_is_event(caption, hm):
    """A post that announces something to attend, not a sale, menu, recap or adoptable-pet photo."""
    c = caption or ""
    if _IG_NEVER.search(c):
        return False
    has_event = bool(_IG_EVENT.search(c))
    if _IG_NOT_EVENT.search(c) and not (hm and has_event):
        return False
    return has_event or bool(hm)


def _ig_accounts():
    try:
        return json.load(open(INSTAGRAM_PATH)).get("accounts", [])
    except Exception as e:
        log("  instagram.json unreadable:", e)
        return []


def ig_fetch(handle, token, limit=25):
    """Recent public posts of a Business/Creator account, newest first. Raises with Meta's message (no token)."""
    fields = f"business_discovery.username({handle}){{username,media.limit({limit}){{caption,timestamp,permalink,media_type,media_url,thumbnail_url}}}}"
    r = S.get(f"https://graph.facebook.com/v27.0/{IG_USER_ID}", params={"fields": fields},
              headers={"Authorization": "OAuth " + token}, timeout=30)
    try:
        js = r.json()
    except ValueError:
        js = {}
    if r.status_code != 200 or "error" in js:
        err = js.get("error") or {}
        raise RuntimeError(f"HTTP {r.status_code} code {err.get('code')}: {str(err.get('message'))[:140]}")
    return ((js.get("business_discovery") or {}).get("media") or {}).get("data") or []


def src_instagram(days):
    token = os.environ.get("IG_TOKEN")
    if not token:
        log("  instagram: no IG_TOKEN, skipped")
        return []
    now = dt.datetime.now(TZ)
    cache = load_json(IG_CACHE_PATH, {})
    out, ok, failed, limited = [], 0, [], False
    for a in _ig_accounts():
        handle = a["handle"]
        slot = int(hashlib.sha1(handle.encode()).hexdigest(), 16) % IG_EVERY_HOURS
        due = handle not in cache or now.hour % IG_EVERY_HOURS == slot or os.environ.get("IG_READ_ALL")
        posts = (cache.get(handle) or {}).get("posts") or []
        if due and not limited:
            try:
                posts = ig_fetch(handle, token)
                cache[handle] = {"at": now.isoformat(timespec="seconds"), "posts": posts}
                ok += 1
            except Exception as e:
                failed.append(handle)
                log(f"  instagram @{handle}: {e}")
                if "code 4:" in str(e) or "code 17:" in str(e) or "code 32:" in str(e):
                    limited = True          # Meta's rate limit: stop asking this hour, use the cache
                if handle not in cache:
                    continue
        elif handle not in cache:
            continue
        nights, closed, n_before = {}, set(), len(out)
        for p in posts:   # newest first
            posted = dt.datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(TZ)
            if (now - posted).days > 21:
                continue
            cap = p.get("caption") or ""
            ds, shut, hm = ig_nights(cap, posted)
            closed |= shut
            if re.search(r"\bprivate\b|\bmembers[ -]only\b|\binvite[ -]only\b", cap.lower()):
                closed |= set(ds)     # a private party is not a public event
                continue
            if a.get("kind") == "org" or not a.get("title"):
                if not ds or not ig_is_event(cap, hm):
                    continue
                if a.get("kind") == "org":
                    place = ig_place(cap) or ((a.get("venue"), a.get("address")) if a.get("venue") else None)
                else:
                    place = (a.get("venue"), a.get("address"))
                title = ig_title(cap)
                if title and place and place[0] and title.lower() in place[0].lower():
                    title = ig_title(cap, use_name=False)     # "Sumits Hot Yoga" is the place, not the event
                if not place or not place[0] or not title:
                    continue          # needs a name and a place to be worth a pin
                for d in ds:
                    nights.setdefault((d, title.lower()), (p, hm, title, place))
            else:
                for d in ds:
                    nights.setdefault((d, ""), (p, hm, None, None))   # the newest post about a night wins
        if a.get("kind") != "org" and a.get("venue"):
            IG_CLOSED.setdefault(a["venue"].lower(), set()).update(closed)
        words = lambda t: set(re.findall(r"[a-z0-9]+", (t or "").lower())) - {"the", "a", "an", "annual", "our"}
        for (d, k) in sorted(nights, key=lambda x: -len(x[1])):
            if (d, k) not in nights or not k:
                continue
            for (d2, k2) in list(nights):
                if d2 == d and k2 and k2 != k and words(k2) <= words(k):
                    p2, hm2, t2, pl2 = nights.pop((d2, k2))
                    p1, hm1, t1, pl1 = nights[(d, k)]
                    nights[(d, k)] = (p1, hm1 or hm2, t1, pl1)
        for (d, _), (p, hm, title, place) in sorted(nights.items()):
            if d in closed or d.weekday() in a.get("skip_weekdays", []):
                continue
            time_tbd = False
            if hm:
                hh, mm = hm
            elif a.get("time"):
                hh, mm = (int(x) for x in a["time"].split(":"))
            else:
                hh, mm, time_tbd = 12, 0, True
            start = dt.datetime.combine(d, dt.time(hh, mm), TZ)
            if start < now - dt.timedelta(hours=3) or (start - now).days > days:
                continue
            cap = re.sub(r"\s+", " ", p.get("caption") or "").strip()
            if title:
                venue, address = place
                same = venue == a.get("venue")
                lat, lng = (a.get("lat"), a.get("lng")) if same else (None, None)
                name = title
            else:
                venue, address, lat, lng = a.get("venue"), a.get("address"), a.get("lat"), a.get("lng")
                name = (a.get("title") or "").format(weekday=start.strftime("%A")) or ig_title(cap) or f"{a['name']} night"
            ev = make_event("instagram", a.get("name") or handle, f"{handle}|{d}|{(title or '').lower()[:40]}", name, start,
                            start + dt.timedelta(hours=float(a.get("hours") or 2)), time_tbd=time_tbd,
                            venue=venue, address=address, lat=lat, lng=lng, url=p.get("permalink"),
                            category=a.get("category") or infer_category(name, cap, "community", campus_ok=bool(a.get("campus"))),
                            description=(cap + " (from @" + handle + " on Instagram)")[:600], organizer=a.get("name") or handle)
            if ev:
                out.append(ev)
        log(f"  instagram @{handle}: {len(posts)} posts, {len(out) - n_before} events")
    keep = {a["handle"] for a in _ig_accounts()}
    cache = {h: v for h, v in cache.items() if h in keep}
    try:
        os.makedirs(os.path.dirname(IG_CACHE_PATH), exist_ok=True)
        json.dump(cache, open(IG_CACHE_PATH, "w"), ensure_ascii=False, indent=0)
    except Exception as e:
        log("  instagram cache not saved:", e)
    if failed and not ok and not cache:
        raise RuntimeError(f"instagram: every account failed ({', '.join(failed[:5])})")   # carry the last run forward
    log(f"  instagram: read {ok} accounts now, {len(failed)} failed{' (rate limit)' if limited else ''}, {len(out)} events")
    return out


DIVEBAR = ("Dive Bar", "1116 Business Loop 70 E, Columbia, MO 65201", 38.9638, -92.3234, "https://divebarcomo.com/live-music/")
_DIVE_TIME = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(?:-\s*\d{1,2}(?::\d{2})?\s*)?([ap])\.?m\b", re.I)

def _dive_time(s):
    m = _DIVE_TIME.search(s)
    if not m:
        return None
    return dt.time(int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0), int(m.group(2) or 0))

def src_divebar(days):
    """Dive Bar (divebarcomo.com/live-music/): a hand-typed list, one line per day:
    "11.20 Robert Watson 5pm + Blake Gardner & The Farmers 8pm". Each act becomes its own event; a line with
    no time ("Dive Bar Whiskey Club (Tickets Required)") is listed with time TBD. The page also states the
    weekly karaoke (Thursday 7pm) and bingo (Sunday 2:30pm) nights, which are added for the coming weeks."""
    venue, address, lat, lng, url = DIVEBAR
    try:
        h = get(url).text
    except Exception as e:
        log("  divebar failed:", e); return []
    text = html.unescape(re.sub(r"<(?:br|/div|/p)[^>]*>", "\n", h))
    text = re.sub(r"<[^>]+>", "", text)
    today = dt.datetime.now(TZ).date()
    horizon = today + dt.timedelta(days=days)
    out = []

    def add(day, title, t, sid, cat=None):
        title = one_line(title.strip(" -–:+*"), 140)
        if not title or day < today or day > horizon:
            return
        start = dt.datetime.combine(day, t or dt.time(0, 0), TZ)
        ev = make_event("divebar", venue, sid, title, start, start + dt.timedelta(hours=3) if t else None, time_tbd=t is None,
                        venue=venue, address=address, lat=lat, lng=lng, url=url, phone="(573) 474-9312",
                        category=cat or infer_category(title, "", "music"), organizer=venue)
        if ev:
            out.append(ev)

    for line in text.splitlines():
        m = re.match(r"\s*(\d{1,2})\.(\d{1,2})\s+(.+)$", line)
        if not m:
            continue
        mo, dd, rest = int(m.group(1)), int(m.group(2)), m.group(3).strip()
        year = today.year + (1 if mo < today.month - 2 else 0)   # "1.9" in a December list is next January
        try:
            day = dt.date(year, mo, dd)
        except ValueError:
            continue
        parts = [p.strip() for p in re.split(r"\s+\+\s+", rest) if p.strip()]
        timed = [p for p in parts if _dive_time(p)]
        if len(parts) > 1 and len(timed) == len(parts):
            for p in parts:   # "Tyler Raney 5pm" / "5-6:30pm Dennis Hodo"
                add(day, _DIVE_TIME.sub("", p).replace("  ", " "), _dive_time(p), f"{day}|{p}")
        else:
            add(day, _DIVE_TIME.sub("", rest).replace("  ", " "), _dive_time(rest), f"{day}|{rest}")
    # Weekly nights stated at the top of the page
    weekly = [("Karaoke Night", 3, dt.time(19, 0), "nightlife"), ("Sunday Bingo", 6, dt.time(14, 30), "community")]
    if re.search(r"(?i)karaoke every thursday", text) or re.search(r"(?i)bingo sundays", text):
        for title, wd, t, cat in weekly:
            if (title.startswith("Karaoke") and not re.search(r"(?i)karaoke", text)) or (title.startswith("Sunday") and not re.search(r"(?i)bingo", text)):
                continue
            d = today + dt.timedelta(days=(wd - today.weekday()) % 7)
            while d <= min(horizon, today + dt.timedelta(days=42)):
                add(d, title, t, f"weekly|{title}|{d}", cat)
                d += dt.timedelta(days=7)
    return out


PIERPONT = ("Pierpont General Store", "7650 MO-163, Columbia, MO 65203", 38.8626355, -92.3147178)
PIERPONT_CATS = {"Live music": "music", "Food + drink": "food", "Community": "community"}

def src_pierpont(days):
    """Pierpont General Store (pierpontstore.com): its site keeps every event in one script file,
    `pierpont-data.js` (`window.PIERPONT_DATA.events`, a JS object literal with ISO start and end times).
    The file name carries a version (?v=…), so read the current one from the home page each run."""
    base = "https://www.pierpontstore.com/"
    try:
        home = get(base).text
        m = re.search(r'<script[^>]+src="(pierpont-data\.js[^"]*)"', home)
        js = get(base + (m.group(1) if m else "pierpont-data.js")).text
    except Exception as e:
        log("  pierpont failed:", e); return []
    i = js.find("events:")
    s = js.find("[", i) if i >= 0 else -1
    if s < 0:
        log("  pierpont: no events list"); return []
    depth = 0
    for k in range(s, len(js)):
        depth += js[k] == "["
        depth -= js[k] == "]"
        if depth == 0:
            break
    arr = re.sub(r'([{,]\s*)([A-Za-z_]\w*)\s*:', r'\1"\2":', js[s:k + 1])   # quote the keys
    arr = re.sub(r",(\s*[}\]])", r"\1", arr)                                  # drop trailing commas
    try:
        items = json.loads(arr)
    except ValueError as e:
        log("  pierpont: could not read events:", e); return []
    now = dt.datetime.now(TZ)
    horizon = now + dt.timedelta(days=days)
    venue, address, lat, lng = PIERPONT
    out = []
    for it in items:
        start, end = parse_dt(it.get("date")), parse_dt(it.get("end"))
        if not start or start > horizon or (end or start) < now - dt.timedelta(hours=3):
            continue
        place = it.get("place") or ""
        img = it.get("image")
        out.append(make_event("pierpont", venue, f"{it.get('title')}|{it.get('date')}", it.get("title"), start, end,
                              venue=venue + (f" ({place})" if place and place != "Pierpont" else ""),
                              address=address, lat=lat, lng=lng, url=base + "#events", phone="(573) 442-2701",
                              category=PIERPONT_CATS.get(it.get("category"), infer_category(it.get("title"), it.get("description") or "")),
                              image=(base + img) if img and not img.startswith("http") else img,
                              description=it.get("description"), organizer=venue))
    return out


def src_moumc(days):
    """Missouri United Methodist Church Concert Series (moumc.org/concert-series): one static page listing
    "October 24, 2026 – Prometheus" lines for the season; every concert starts at 7 PM and is open to the public."""
    url = "https://moumc.org/concert-series"
    try:
        html_ = get(url).text
    except Exception as e:
        log("  moumc failed:", e); return []
    text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?is)<(script|style).*?</\1>", "", re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>", "\n", html_))))
    now = dt.datetime.now(TZ)
    horizon = now + dt.timedelta(days=days)
    out = []
    for m in re.finditer(r"([A-Z][a-z]{2,8})\.? (\d{1,2}), (20\d\d)\s*[–—-]\s*([^\n]{3,90})", text):
        try:
            start = dt.datetime.strptime(f"{m.group(1)[:3]} {m.group(2)} {m.group(3)} 19:00", "%b %d %Y %H:%M").replace(tzinfo=TZ)
        except ValueError:
            continue
        if start < now - dt.timedelta(hours=3) or start > horizon:
            continue
        name = m.group(4).strip()
        title = f"MUMC Concert Series: {name}"
        out.append(make_event("moumc", "MUMC Concert Series", f"{name}|{start:%Y-%m-%d}", title, start,
                              venue="Missouri United Methodist Church", address="204 S 9th St, Columbia, MO 65201",
                              lat=38.94894, lng=-92.32709, url=url, phone="(573) 443-3111", price="Adults $20, students and children free",
                              category="music", organizer="Missouri United Methodist Church"))
    return out


def src_boonehistory(days):
    """Boone County History & Culture Center (boonehistory.org/events): a short listing page, one WordPress page per
    event with date, place and "5pm - 6:30pm" in the header block. Membership meetings are skipped (members only)."""
    base = "https://boonehistory.org/events/"
    try:
        listing = get(base).text
    except Exception as e:
        log("  boonehistory failed:", e); return []
    links = list(dict.fromkeys(re.findall(r'href="(https://boonehistory\.org/events/[a-z0-9-]+-20\d\d-\d\d-\d\d/)"', listing)))
    now = dt.datetime.now(TZ)
    horizon = now + dt.timedelta(days=days)
    out = []
    for link in links[:25]:
        try:
            page = get(link).text
            title = html.unescape(re.sub(r"<[^>]+>", "", re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S).group(1))).strip()
            day = re.search(r'startDate="(\d{4}-\d\d-\d\d)"', page).group(1)
        except Exception as e:
            log("  boonehistory page failed:", link, e); continue
        if re.search(r"(?i)membership meeting|board meeting", title):
            continue
        tm = re.search(r'class="time">(.*?)</p>', page, re.S)
        times = re.findall(r"(\d{1,2})(?::(\d\d))?\s*([ap])m", re.sub(r"<[^>]+>", "", tm.group(1)), re.I) if tm else []
        def at(t):
            h, mi, ap = int(t[0]) % 12, int(t[1] or 0), t[2].lower()
            return dt.datetime.fromisoformat(day).replace(hour=h + (12 if ap == "p" else 0), minute=mi, tzinfo=TZ)
        start = at(times[0]) if times else dt.datetime.fromisoformat(day).replace(hour=10, tzinfo=TZ)
        end = at(times[1]) if len(times) > 1 else None
        if start < now - dt.timedelta(hours=3) or start > horizon:
            continue
        place = re.search(r'class="location">.*?</i>\s*([^<]*)<', page, re.S)
        desc = re.search(r"<h3>About</h3>(.*?)</div>", page, re.S)
        img = re.search(r'property="og:image" content="([^"]+)"', page)
        cat = "music" if re.search(r"(?i)concert|music|opera", title) else ("family" if re.search(r"(?i)kids|youth|family", title) else "community")
        out.append(make_event("boonehistory", "Boone County History & Culture Center", link, title, start, end=end,
                              time_tbd=not times, venue="Boone County History & Culture Center",
                              address="3801 Ponderosa St, Columbia, MO 65201", lat=None, lng=None, url=link,
                              phone="(573) 443-8936", category=cat, image=img.group(1) if img else None,
                              description=strip_html(desc.group(1))[:600] if desc else None,
                              organizer="Boone County Historical Society"))
    return [e for e in out if e]


SOURCES = [src_mizzou, src_engage, src_visitcolumbia, src_eventbrite, src_allevents, src_baselocal, src_bluenote, src_dbrl,
           src_posh, src_tribe, src_vox, src_ics, src_extra,
           src_squarespace, src_ragtag, src_stephens, src_talkinghorse, src_mizzouarts, src_wealwaysswing, src_lyceum, src_caam,
           src_tockify, src_ccis, src_macaronikid, src_comotickets, src_chamber, src_runsignup, src_pierpont, src_divebar, src_cps, src_weekly, src_instagram, src_moumc, src_boonehistory]

# ----------------------------------------------------------------- merge
DEDUPE_STOP = set("the a an of at in on and or for with to vs v am pm presents presented by featuring feat ft live event "
                  "columbia mo university concert series tour".split())


def sig_words(title):
    """Key words of a title for matching the same event under different names:
    'Mizzou Volleyball vs. Tennessee - 2 PM' and 'Volleyball - Missouri vs. Tennessee' → {mizzou, volleyball, tennessee}."""
    t = re.sub(r"(?i)\b(missouri|mizzou|tigers?)\b", "mizzou", title.lower().replace("’", "'"))
    t = re.sub(r"(?i)\bwomen'?s\b", "women", t)
    t = re.sub(r"(?i)\bmen'?s\b", "men", t)
    return {w for w in re.findall(r"[a-z0-9&]+", t) if w not in DEDUPE_STOP and not w.isdigit()}


def same_event_words(a, b):
    """Same start time, mostly the same key words, and not far apart: one event under two titles.
    A game ("Mizzou Football vs. Kentucky" on Visit Columbia at 5 PM, "Football - Missouri vs. Kentucky" on
    Mizzou's own calendar at 6:30 PM) is one event even at different times on the same day, as long as one
    listing comes from an aggregator; the merge then keeps the team's own time."""
    wa, wb = sig_words(a["title"]), sig_words(b["title"])
    if a["start"] != b["start"]:
        game = re.search(r"(?i)\bvs\.?\b", a["title"]) and re.search(r"(?i)\bvs\.?\b", b["title"])
        agg = (a["source"] in AGGREGATOR_SOURCES) != (b["source"] in AGGREGATOR_SOURCES)
        if not (game and agg and a["start"][:10] == b["start"][:10] and min(len(wa), len(wb)) >= 3 and wa == wb):
            return False
        return True
    if min(len(wa), len(wb)) < 2 or len(wa & wb) / min(len(wa), len(wb)) < 0.6:
        return False
    if a.get("lat") is not None and b.get("lat") is not None and haversine_km((a["lat"], a["lng"]), (b["lat"], b["lng"])) > 0.8:
        return False
    return True


# Problem reports from the apps (worker /fixes): only changes that 3 different people agreed on arrive here.
FIXES_URL = os.environ.get("COMO_FIXES_URL", "https://comoevents-social.comoevent.workers.dev/fixes")

def apply_user_fixes(events):
    """cancelled: drop the event. time: move the start to the reported time (same day, same length).
    place: use the reported place and look up its pin. 'other' only goes into the daily check report."""
    try:
        fixes = S.get(FIXES_URL, timeout=15).json().get("fixes", [])
    except Exception as e:
        log("  fixes unavailable:", e); return events
    by_id = {}
    for f in fixes:
        by_id.setdefault(f.get("id"), []).append(f)
    out = []
    for e in events:
        fs = by_id.get(e["id"], [])
        if any(f["kind"] == "cancelled" for f in fs):
            log(f"  fix: dropped cancelled '{e['title']}' ({len(fs)} report groups)")
            continue
        for f in fs:
            if f["kind"] == "time" and re.match(r"^\d{2}:\d{2}$", f.get("value") or ""):
                st = dt.datetime.fromisoformat(e["start"])
                hh, mm = map(int, f["value"].split(":"))
                new = st.replace(hour=hh, minute=mm)
                if e.get("end"):
                    e["end"] = (dt.datetime.fromisoformat(e["end"]) + (new - st)).isoformat()
                e["start"], e["timeTBD"], e["allDay"] = new.isoformat(), False, False
                e["corrected"] = sorted(set(e.get("corrected") or []) | {"time"})
                log(f"  fix: '{e['title']}' now starts {f['value']}")
            elif f["kind"] == "place" and (f.get("value") or "").strip():
                place = one_line(f["value"], 120)
                known = venue_lookup(place) or {}
                g = (known.get("lat"), known.get("lng"), known.get("name") or place, known.get("address")) if known.get("lat") else geocode(place, None)
                if g:
                    e["lat"], e["lng"] = g[0], g[1]
                    e["venue"], e["address"] = place, g[3] or e.get("address")
                    e["corrected"] = sorted(set(e.get("corrected") or []) | {"place"})
                    log(f"  fix: '{e['title']}' now at {place}")
        out.append(e)
    return out


# Sites that copy other people's listings. On a merge their record loses to the organizer's own calendar.
AGGREGATOR_SOURCES = {"allevents", "baselocal", "macaronikid", "vox", "visitcolumbia"}


def dedupe(events, previous=()):
    """Merge the same event listed by several sources: same normalized title (or one title containing the
    other) on the same local date. Showtimes from ONE source at different times stay separate (a film's
    1 pm and 6:30 pm screenings, a matinee and an evening show).

    Every event keeps a STABLE id across runs, because saved events, reminders, invites and reports point at
    it: (1) an id one of its listings had in the previous feed, else (2) the id the previous feed used for the
    same title at the same start, else (3) the smallest of its listings' ids, so the order sources answer in does not matter.
    An id borrowed by title is never given to two events. Until Nov 28 2026 a merged event took whichever
    listing came first, which changed when sources answered in a different order or an aggregator dropped
    its copy."""
    previous_ids = {p.get("id") for p in previous}
    prev_by_title = {}
    for p in previous:
        prev_by_title.setdefault((norm_key(p.get("title") or "")[:40], (p.get("start") or "")[:16]), p.get("id"))
    by_key = {}
    order = []
    for e in events:
        nk = norm_key(e["title"])
        day = e["start"][:10]
        candidates = []
        for k2 in order:
            if k2[1] != day:
                continue
            other = norm_key(by_key[k2]["title"])
            short, long_ = sorted((nk, other), key=len)
            if k2[0] == nk[:40] or (len(short) >= 12 and short in long_) or same_event_words(by_key[k2], e):
                candidates.append(k2)
        same_time = [k2 for k2 in candidates if by_key[k2]["start"] == e["start"]]
        other_source = [k2 for k2 in candidates if by_key[k2]["source"] != e["source"]]
        key = (same_time or other_source or [None])[0]
        if key is None:
            key = (nk[:40], day, e["start"])
            by_key[key] = e
            order.append(key)
            e["alsoOn"] = []
            continue
        a = by_key[key]
        # Prefer the organizer's own calendar over a copy on an aggregator: the venue or host updates its own
        # listing first, so on every run its time, place and text win (the Wassail Stroll was 2-5 PM on The
        # District's calendar but 8 PM on AllEvents). Then coordinates, an exact time, richer text.
        def score(x):
            return (x["source"] not in AGGREGATOR_SOURCES, not x["timeTBD"], x["lat"] is not None,
                    bool(x.get("description")), bool(x.get("imageUrl")))
        keep, drop = (a, e) if score(a) >= score(e) else (e, a)
        for k in ("lat", "lng", "venue", "address", "phone", "price", "imageUrl", "description", "ticketUrl", "end"):
            if keep.get(k) in (None, "") and drop.get(k):
                if k == "end" and drop[k] <= keep["start"]:
                    continue  # a copy's end can precede this start when the two sites disagree on AM/PM
                keep[k] = drop[k]
        if keep.get("category") == "community" and drop.get("category") not in (None, "community"):
            keep["category"] = drop["category"]
            keep["audience"] = drop.get("audience") or keep.get("audience")
        merged_cats = [keep.get("category")] + [c for c in (keep.get("categories") or []) + (drop.get("categories") or [])
                                                if c != keep.get("category")]
        keep["categories"] = [c for i, c in enumerate(merged_cats) if c and c not in merged_cats[:i]][:4]
        if len(keep["categories"]) > 1 and "community" in keep["categories"]:
            keep["categories"].remove("community")
        if keep["timeTBD"] and not drop["timeTBD"]:
            keep["start"], keep["timeTBD"], keep["allDay"] = drop["start"], False, drop["allDay"]
            # the placeholder end (TBD noon + hours) no longer fits the real start: take the copy's end, or none
            keep["end"] = drop.get("end") if drop.get("end") and drop["end"] > keep["start"] else None
        keep["alsoOn"] = list({*(a.get("alsoOn") or []), *(e.get("alsoOn") or []),
                               *( [drop["url"]] if drop.get("url") and drop["url"] != keep.get("url") else [] )})
        keep["_ids"] = {*(a.get("_ids") or {a["id"]}), *(e.get("_ids") or {e["id"]})}
        by_key[key] = keep
    # Multi-day repeats of one listing share an id on purpose (one page with an end date), so ids that come
    # from the listings themselves may repeat. Only an id borrowed by title (step 2) is checked for clashes.
    groups = [(by_key[k], by_key[k].pop("_ids", None) or {by_key[k]["id"]}) for k in order]
    ids_now = {i for _, ids in groups for i in ids}
    borrowed, out = set(), []
    for e, ids in groups:
        known = sorted(ids & previous_ids)
        same = prev_by_title.get((norm_key(e["title"])[:40], e["start"][:16]))
        if known:
            e["id"] = known[0]
        elif same and same not in ids_now and same not in borrowed:
            e["id"] = same
            borrowed.add(same)
        else:
            e["id"] = min(ids)    # new event: same answer whatever order the sources came in
        out.append(e)
    return out

# ---------- smart search tags + quality score ----------
SEARCH_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "search.json")
MU_CAMPUS = (38.9404, -92.3277)   # Francis Quadrangle
# Venues people know by name; an event there is likelier to be worth a look.
KNOWN_VENUES = r"missouri theatre|jesse (hall|auditorium)|blue note|rose music hall|memorial stadium|faurot|mizzou arena|hearnes|ragtag|rhynsburger|stephens|missouri symphony|talking horse|maplewood barn|columbia art league|orr street|north village|cooper'?s landing|logboat|broadway hotel|tiger hotel|flat branch|stephens lake|shelter gardens|boone county fair|arcade district|memorial student union|museum of art|state historical society|sinquefield|daniel boone|forum christian|shanthi mandir|cosmo park"
_CONCEPT_RX = None

def _rx(terms):
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(terms) + r")(?![a-z0-9])", re.I)

def concept_rules():
    global _CONCEPT_RX
    if _CONCEPT_RX is None:
        data = load_json(SEARCH_PATH, {"concepts": {}})
        _CONCEPT_RX = [(k, _rx(c["match"]) if c.get("match") else None, _rx(c["venue"]) if c.get("venue") else None,
                        c.get("category") or ("@" + c["audience"] if c.get("audience") else None), c.get("parent"),
                        bool(c.get("venueStrong"))) for k, c in data["concepts"].items()]
    return _CONCEPT_RX

WORSHIP_PLACE = re.compile(r"(?<![a-z])(church|chapel|cathedral|parish|mandir|temple|mosque|masjid|islamic center|synagogue|congregation|gurd?u?wara|ministries|newman center)(?![a-z])", re.I)
NOT_WORSHIP = re.compile(r"\b(market|bookmobile|quilt|sale|blood drive|wrestling|vs\.?|library)\b", re.I)

def split_place(e):
    """'New Heights Church parking lot · 408 N. Route B, Hallsville' → venue + address, so the geocoder
    and venue table can read them (library bookmobile stops, MU Engage 'Room | Building')."""
    v = e.get("venue") or ""
    for sep in (" · ", " | "):
        if sep in v:
            a, b = (x.strip() for x in v.split(sep, 1))
            if re.search(r"\d", b) and re.search(r"[A-Za-z]{3}", b) and not re.search(r"\d", a[:4]):
                e["venue"] = a
                if not e.get("address") or e["address"].startswith(v):
                    e["address"] = b if re.search(r"(?i)\bMO\b|missouri|columbia", b) else b + ", MO"
            elif re.search(r"(?i)hall|center|building|library|union", b):
                e["venue"] = b + " (" + a + ")"   # "The Bridge | 220 Townsend Hall" → building first
            break


def building_name(v):
    """Campus place names without room numbers or trailing boilerplate."""
    if not v:
        return v
    b = re.sub(r"(?i)\b(room|rm\.?)\s*[\w-]+", "", v)
    b = re.sub(r"(?i)\s*(university of missouri.*|columbia,? missouri.*|united states)$", "", b)
    b = re.sub(r"\(.*?\)", "", b)
    b = re.sub(r"^[A-Za-z]?\d+[A-Za-z]*\s+|\s+[A-Za-z]?\d+[A-Za-z]*(\s|$)", " ", b)
    return re.sub(r"\s+", " ", b).strip(" -|,") or v


def event_start(e):
    return dt.datetime.fromisoformat(e["start"])


_PR_AMT = r"\$\s?(\d{1,4}(?:\.\d{1,2})?)"
_PR_RANGE = re.compile(r"(?:\$\s?)?(\d{1,4}(?:\.\d{1,2})?)\s*(?:-|–|—|to)\s*\$\s?(\d{1,4}(?:\.\d{1,2})?)")
_PR_SINGLE = re.compile(_PR_AMT)
# An amount followed by these is a drink or food special, a discount or a prize, not the way in.
_PR_NOT_ENTRY = re.compile(r"^\W{0,3}(?:\w+\s){0,2}?(drinks?|wells?|beers?|shots?|pitchers?|domestics?|draft|drafts|cocktails?|"
                           r"margs?|margaritas?|mimosas?|tacos?|wings?|slices?|burgers?|apps|appetizers|food|off|"
                           r"specials?|bottles?|cans?|prize|cash|pot|gift card|bucket|buckets|bombs?|teas?|seltzers?|wine)\b", re.I)
_PR_ENTRY_CTX = re.compile(r"(?i)\b(cover|admission|tickets?|entry|at the door|doors?|advance|adv|presale|general admission|"
                           r"ga|cost|price|entrance|fee|suggested donation|to enter|per person|pp|dos)\b")
_PR_FREE_TEXT = re.compile(r"(?i)\b(no cover|free (admission|entry|event|show|concert|to attend|and open|for all|for everyone)|"
                           r"admission is free|free to the public|no charge|no cost)\b")


def price_range(price, text=""):
    """(lo, hi) in dollars from the price field, or from clear admission wording in the title/description
    ("$10 cover", "tickets $15-20", "no cover"). (0, 0) = free, (0, 20) = "students free, adults $20".
    None = we don't know. Drink and food specials ("$2 wells") never count as the price to get in."""
    def amounts(s, need_ctx):
        found = []
        taken = []
        for m in _PR_RANGE.finditer(s):
            a, b = float(m.group(1)), float(m.group(2))
            if _PR_NOT_ENTRY.match(s[m.end():m.end() + 30]):
                continue
            if need_ctx and not _PR_ENTRY_CTX.search(s[max(0, m.start() - 35):m.end() + 25]):
                continue
            found += [a, b]
            taken.append((m.start(), m.end()))
        for m in _PR_SINGLE.finditer(s):
            if any(a <= m.start() < b for a, b in taken):
                continue
            if _PR_NOT_ENTRY.match(s[m.end():m.end() + 30]):
                continue
            if need_ctx and not _PR_ENTRY_CTX.search(s[max(0, m.start() - 35):m.end() + 25]):
                continue
            found.append(float(m.group(1)))
        return [x for x in found if 0 <= x <= 500]
    p = (price or "").strip()
    if p:
        nums = amounts(p, need_ctx=False)
        if not nums and re.fullmatch(r"\d{1,3}(?:\.\d{2})?", p):
            nums = [float(p)]
        free = bool(re.search(r"(?i)\bfree\b|no cover|no charge|no cost|at no cost", p)) or (nums and max(nums) == 0)
        nums = [x for x in nums if x > 0]
        if nums:
            return (0.0 if free else min(nums), max(nums))
        if free:
            return (0.0, 0.0)
    t = text or ""
    nums = [x for x in amounts(t, need_ctx=True) if x > 0]
    if nums:
        return (0.0 if _PR_FREE_TEXT.search(t) and re.search(r"(?i)\b(students?|kids?|children|members?|under \d+)\b[^.]{0,30}\bfree\b|\bfree\b[^.]{0,20}\b(students?|kids?|children|members?)\b", t) else min(nums), max(nums))
    for m in _PR_FREE_TEXT.finditer(t):
        # "free for all Mizzou students", "children 17 and under receive FREE admission with an adult ticket":
        # free only for some people, so the price is unknown, not free.
        around = t[max(0, m.start() - 45):m.end() + 40]
        if re.search(r"(?i)\b(students?|children|kids?|members?|under \d+|\d+ and under|with (the )?purchase|with (a|an|your) (paid|adult)|mu id|ticket holders?)\b", around):
            continue
        return (0.0, 0.0)
    return None


def add_prices(events):
    """priceMin / priceMax on every event whose price we can read (see price_range)."""
    for e in events:
        r = price_range(e.get("price"), f"{e.get('title') or ''}\n{e.get('description') or ''}")
        e.pop("priceMin", None); e.pop("priceMax", None)
        if r:
            lo, hi = r
            e["priceMin"] = int(lo) if lo == int(lo) else round(lo, 2)
            e["priceMax"] = int(hi) if hi == int(hi) else round(hi, 2)


def enrich(events):
    """Adds `tags` (smart-search concepts; "x~" = only the description mentions it), the `religious`
    category, and `score` (0-100: picture, clear title, known venue, downtown/campus, details, how
    many sites list it; repeats of the same weekly thing score lower)."""
    rules = concept_rules()
    title_counts = {}
    for e in events:
        k = re.sub(r"[^a-z0-9]+", " ", (e.get("title") or "").lower()).strip()
        title_counts[k] = title_counts.get(k, 0) + 1
    for e in events:
        title = e.get("title") or ""
        place = " ".join(x for x in (e.get("venue"), e.get("organizer") if isinstance(e.get("organizer"), str) else None) if x)
        org = e.get("organizer") if isinstance(e.get("organizer"), str) else ""
        desc = (e.get("description") or "")[:500]
        cats = list(e.get("categories") or [e.get("category") or "community"])
        strong, weak = set(), set()
        for key, rx, vrx, cat, parent, venue_strong in rules:
            strong_text = f"{title} \n {place}" if venue_strong else f"{title} \n {org}"
            if key == "free":
                if re.search(r"\bfree\b|no cost|no charge", f"{e.get('price') or ''} {title}", re.I):
                    strong.add(key)
                continue
            if cat and (cat in cats or (cat[0] == "@" and cat[1:] in (e.get("audience") or []))):
                strong.add(key)
            elif rx and rx.search(strong_text):
                strong.add(key)
            elif (vrx and place and vrx.search(place)) or (rx and place and rx.search(place)) or (rx and desc and rx.search(desc)):
                weak.add(key)
        lat, lng = e.get("lat"), e.get("lng")
        if lat is not None:
            if haversine_km((lat, lng), DOWNTOWN) <= 1.0: strong.add("downtown")
            if haversine_km((lat, lng), MU_CAMPUS) <= 1.3: strong.add("campus")
        if e.get("source") == "mizzou": strong.add("campus")
        for key, rx, vrx, cat, parent, _ in rules:   # a Hindu temple event is also religious, an AI talk is also tech
            if parent and key in strong: strong.add(parent)
            if parent and key in weak and parent not in strong: weak.add(parent)
        if "sports" in cats:   # "Missouri vs. Tennessee Tech", "vs. Central Methodist"
            for k in ("religious", "christian", "tech", "ai"):
                strong.discard(k); weak.discard(k)
        religious = "religious" in strong or (WORSHIP_PLACE.search(place or "") and not NOT_WORSHIP.search(title)
                                               and e.get("source") != "dbrl"
                                               and cats[0] not in ("music", "arts", "sports", "nightlife", "party"))
        if religious:
            strong.add("religious"); weak.discard("religious")
            if "religious" not in cats:
                cats = (["religious"] + cats) if cats[0] == "community" else (cats[:1] + ["religious"] + cats[1:])
        e["categories"] = cats[:4]
        e["tags"] = sorted(strong) + sorted(k + "~" for k in weak - strong)

        # Quality
        q = 0
        img = e.get("imageUrl") or ""
        if img and not e.get("imageGenerated") and not re.search(r"placeholder|default|logo|/img/gen/", img, re.I): q += 22
        letters = [ch for ch in title if ch.isalpha()]
        caps = sum(ch.isupper() for ch in letters) / max(len(letters), 1)
        if 8 <= len(title) <= 75: q += 14
        elif len(title) > 75: q += 6
        if caps > 0.6 and len(letters) > 8: q -= 6
        if re.search(r"cancel+ed|postponed", title, re.I): q -= 60
        if re.search(r"\b(office hours|drop.in|meeting|deadline|registration|committee|orientation|session \d|"
                     r"study hall|tutoring|check.in|weekly|board of|council|info session|hours)\b", title, re.I): q -= 10
        v = e.get("venue") or ""
        if v and re.search(KNOWN_VENUES, v, re.I): q += 16
        elif v and venue_lookup(v): q += 8
        elif v: q += 3
        if "downtown" in strong or "campus" in strong: q += 14
        elif lat is not None and min(haversine_km((lat, lng), DOWNTOWN), haversine_km((lat, lng), MU_CAMPUS)) <= 3: q += 6
        if len(e.get("description") or "") > 120: q += 6
        if e.get("ticketUrl") or e.get("url"): q += 3
        if e.get("price"): q += 2
        q += min(len(e.get("alsoOn") or []), 2) * 8
        if re.search(r"\b(festival|fest|concert|live|tour|gala|parade|fair|showcase|homecoming|premiere|vs\.?|game day|tailgate)\b", title, re.I): q += 7
        n = title_counts.get(re.sub(r"[^a-z0-9]+", " ", title.lower()).strip(), 1)
        if n >= 4: q -= 12
        elif n >= 2: q -= 4
        e["score"] = max(0, min(100, q + 10))
        try:
            md = (int(e["start"][5:7]), int(e["start"][8:10]))
        except (KeyError, ValueError):
            md = None
        e.pop("badge", None)
        for f in FEATURED:
            if md and f["tag"] in strong and f["start"] <= md <= f["end"]:
                e["badge"] = f["emoji"]
                e["score"] = min(100, e["score"] + f["boost"])
                break
    return events

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "events.json"))
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--max-geocode", type=int, default=80)
    ap.add_argument("--only", help="comma list of sources to run")
    args = ap.parse_args()
    GEOCODE_BUDGET["n"] = args.max_geocode

    now = dt.datetime.now(TZ)
    lo = (now - dt.timedelta(days=KEEP_ENDED_DAYS))
    hi = now + dt.timedelta(days=args.days)
    # Previous feed: if a source fails or returns nothing (site down, bot block on the
    # CI runner, parser broken), keep its last known events instead of dropping them.
    previous = load_json(args.out, {}).get("events", [])
    # Carry-forward is keyed by the reader function that made an event ("via"), not its source id: one
    # reader can feed several sources (src_ics → shanthimandir, arcadedistrict, …; src_tribe → cooperslanding).
    # Older feeds have no "via"; their events are keyed by source id and picked up as leftovers below.
    prev_by_via = {}
    for e in previous:
        prev_by_via.setdefault(e.get("via") or e.get("source"), []).append(e)
    fn_names = {fn.__name__[4:] for fn in SOURCES}

    all_events = []
    stats = {}
    for fn in SOURCES:
        name = fn.__name__[4:]
        if args.only and name not in args.only.split(","):
            evs = prev_by_via.get(name, [])
            log(f"[{name}] skipped (--only); carrying {len(evs)} events forward")
            all_events += evs
            continue
        t0 = time.time()
        try:
            evs = [e for e in fn(args.days) if e]
        except Exception as e:
            log(f"[{name}] FAILED: {e}")
            evs = []
        for e in evs:
            e["via"] = name
        if not evs and prev_by_via.get(name):
            evs = prev_by_via[name]
            log(f"[{name}] returned nothing; carrying {len(evs)} previous events forward")
            stats[name] = {"carriedForward": len(evs)}
        else:
            stats[name] = len(evs)
            # One reader feeds several sources (tribe: cooperslanding + jabberwocky): if one site failed while
            # the others worked, keep that site's previous events instead of dropping it (seen 2026-11-17).
            got = {e.get("source") for e in evs}
            lost = [e for e in prev_by_via.get(name, []) if e.get("source") not in got]
            if evs and lost:
                log(f"[{name}] sources missing this run: {sorted({e.get('source') for e in lost})}; carrying {len(lost)} events forward")
                evs = evs + lost
        log(f"[{name}] {len(evs)} events in {time.time()-t0:.1f}s")
        all_events += evs
    if args.only:
        # Leftovers from an older feed without "via" (keyed by source id): keep them unless a reader
        # that ran this time already produced that source.
        ran = set(args.only.split(","))
        produced = {e.get("source") for e in all_events if e.get("via") in ran}
        for key, evs in prev_by_via.items():
            if key not in fn_names and key not in produced:
                all_events += evs

    # window + geocode + radius
    kept = []
    for e in all_events:
        st = parse_dt(e["start"])
        en = parse_dt(e["end"]) if e.get("end") else None
        # Effective end like the apps: no end time = 3 hours (all-day = the whole day).
        if (en or st + dt.timedelta(hours=24 if e.get("allDay") else 3)) < lo or st > hi:
            continue
        if e.get("venue") and re.match(r"^columbia(,| mo| misso?urr?i|$)", e["venue"].strip(), re.I):
            e["venue"] = None
        split_place(e)
        known = venue_lookup(e.get("venue"))
        if known and "lat" in known and e["source"] in ("allevents", "visitcolumbia", "baselocal", "dbrl", "vox", "posh", "cooperslanding",
                                                 "mosy", "cec", "talkinghorse", "mizzouarts", "wealwaysswing", "caam"):
            e["lat"], e["lng"] = known["lat"], known["lng"]
            e["address"] = e.get("address") or known.get("address")
            e["phone"] = e.get("phone") or known.get("phone")
        geovenue = e.pop("_geovenue", None) or e.get("venue")   # MU Engage: map the building, not the room
        if e["lat"] is None and (e.get("venue") or e.get("address")):
            g = geocode(geovenue, e.get("address"))
            if not g and building_name(geovenue) != geovenue:   # "Strickland Hall Room 105 …" → "Strickland Hall"
                g = geocode(building_name(geovenue), None)
            if g:
                e["lat"], e["lng"], v, a = g
                e["venue"] = e.get("venue") or v
                e["address"] = e.get("address") or a
        if e["lat"] is not None and haversine_km((e["lat"], e["lng"]), DOWNTOWN) > RADIUS_KM and e["source"] not in FAR_OK_SOURCES:
            continue
        # A place in another town that the geocoder matched to something in Columbia ("The Quad at Lincoln
        # University" landed on Mizzou's Francis Quadrangle): the venue or address names the other town.
        if e["source"] not in FAR_OK_SOURCES and FAR_TOWN.search(f"{e.get('venue') or ''} | {e.get('address') or ''}"):
            continue
        kept.append(e)
    save_json(GEOCACHE_PATH, GEOCACHE)
    # Page cache: drop pages past their 14-day freshness so it doesn't grow forever.
    cutoff = time.time() - 14 * 86400
    for url in [u for u, ent in PAGECACHE.items() if ent.get("t", 0) < cutoff]:
        del PAGECACHE[url]
    save_json(PAGECACHE_PATH, PAGECACHE)

    merged = dedupe(kept, previous=previous)
    if IG_CLOSED:   # "closed this Sunday" on a venue's Instagram cancels that day's weekly listing there too
        before = len(merged)
        merged = [e for e in merged if e["start"][:10] not in {str(d) for d in IG_CLOSED.get((e.get("venue") or "").lower(), ())}]
        if len(merged) < before:
            log(f"instagram: dropped {before - len(merged)} listing(s) on days the venue posted it is closed")
    merged = apply_user_fixes(merged)
    # Only the next two months: events further out are often placeholders and aren't taken seriously.
    horizon = now + dt.timedelta(days=HORIZON_DAYS)
    merged = [e for e in merged if event_start(e) <= horizon]
    for e in merged:  # carried-forward and venue-table text never went through make_event's cleaning
        for k, n in (("price", 140), ("venue", 120), ("address", 160), ("organizer", 120)):
            if isinstance(e.get(k), str):
                e[k] = one_line(e[k], n)
        if isinstance(e.get("title"), str) and re.search(r"<[A-Za-z/]|&[#a-zA-Z0-9]+;", e["title"]):
            e["title"] = one_line(e["title"], 160) or e["title"]
        if isinstance(e.get("description"), str) and re.search(r"<[A-Za-z/]|&[#a-zA-Z0-9]+;", e["description"]):
            e["description"] = strip_html(e["description"], 600)
    enrich(merged)
    add_prices(merged)
    merged.sort(key=lambda e: e["start"])
    with_geo = sum(1 for e in merged if e["lat"] is not None)
    feed = {
        "generatedAt": now.isoformat(timespec="seconds"),
        "city": "Columbia, MO", "center": {"lat": DOWNTOWN[0], "lng": DOWNTOWN[1]},
        "sources": stats, "count": len(merged), "withCoordinates": with_geo,
        "events": merged,
    }
    with open(args.out, "w") as f:
        json.dump(feed, f, ensure_ascii=False, separators=(",", ":"))
    log(f"wrote {args.out}: {len(merged)} events ({with_geo} with coordinates), geocode budget left {GEOCODE_BUDGET['n']}")

if __name__ == "__main__":
    main()
