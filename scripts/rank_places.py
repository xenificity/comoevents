#!/usr/bin/env python3
"""Every bar, club, restaurant, cafe, theater and fun spot in Columbia, ranked by how lively it is.

Starts from the Places tab list (docs/places.json, built by build_places.py from Visit Columbia's directory
and feed/places-extra.json) and adds what OpenStreetMap knows (Overpass API, ODbL: "© OpenStreetMap
contributors" is shown in the app). OSM answers are cached for 7 days in feed/cache/osm_places.json.

"Lively" has no public crowd data, so the score (0-100) is built from signals we do have:
  - events we have seen there since Oct 2026 (feed/stats/seen.json) and events coming up (feed/events.json)
  - how often the place posts on Instagram (feed/cache/instagram.json, accounts in feed/instagram.json)
  - the kind of place (a nightclub or music venue draws more people at night than a cafe)
  - how close it is to downtown and campus, where people walk between places
The app labels the top 30 "Popular" and sorts the Places tab by this score.

Writes docs/places2.json and CoMoEvents/Resources/places2.json (app 1.4+). docs/places.json stays as it is
for older app versions, which don't know the "food" group.
  python3 scripts/rank_places.py [--refresh-osm]
"""
import argparse, datetime as dt, json, math, os, re, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "feed"))
import aggregate as A   # noqa: E402

PLACES = os.path.join(ROOT, "docs", "places.json")
SEEN = os.path.join(ROOT, "feed", "stats", "seen.json")
EVENTS = os.path.join(ROOT, "feed", "events.json")
IG_ACCOUNTS = os.path.join(ROOT, "feed", "instagram.json")
IG_CACHE = os.path.join(ROOT, "feed", "cache", "instagram.json")
OSM_CACHE = os.path.join(ROOT, "feed", "cache", "osm_places.json")
OUT_WEB = os.path.join(ROOT, "docs", "places2.json")
OUT_APP = os.path.join(ROOT, "CoMoEvents", "Resources", "places2.json")

BBOX = "38.88,-92.42,39.02,-92.22"
OVERPASS = "https://overpass-api.de/api/interpreter"
QUERY = f"""[out:json][timeout:50];(
nwr["amenity"~"^(bar|pub|nightclub|restaurant|cafe|biergarten|theatre|cinema|arts_centre|events_venue|music_venue|ice_cream)$"]({BBOX});
nwr["leisure"~"^(bowling_alley|amusement_arcade|escape_game|dance|miniature_golf|trampoline_park)$"]({BBOX});
nwr["craft"~"^(brewery|winery|distillery)$"]({BBOX});
nwr["tourism"~"^(museum|gallery)$"]({BBOX}););out center tags;"""

KIND = {  # OSM value -> (our group, kind weight 0-20, label)
    "nightclub": ("nightlife", 20, "Nightclub"), "music_venue": ("culture", 18, "Music venue"),
    "bar": ("nightlife", 15, "Bar"), "pub": ("nightlife", 14, "Pub"), "biergarten": ("nightlife", 13, "Beer garden"),
    "brewery": ("nightlife", 12, "Brewery"), "winery": ("nightlife", 9, "Winery"), "distillery": ("nightlife", 9, "Distillery"),
    "events_venue": ("culture", 10, "Event venue"), "theatre": ("culture", 11, "Theater"), "cinema": ("culture", 9, "Cinema"),
    "arts_centre": ("culture", 8, "Arts center"), "museum": ("culture", 6, "Museum"), "gallery": ("culture", 6, "Gallery"),
    "restaurant": ("food", 7, "Restaurant"), "cafe": ("coffee", 8, "Cafe"), "ice_cream": ("coffee", 6, "Ice cream"),
    "bowling_alley": ("fun", 12, "Bowling"), "amusement_arcade": ("fun", 11, "Arcade"), "escape_game": ("fun", 9, "Escape room"),
    "dance": ("fun", 10, "Dance hall"), "miniature_golf": ("fun", 7, "Mini golf"), "trampoline_park": ("fun", 8, "Trampoline park"),
}
GROUP_WEIGHT = {"nightlife": 14, "fun": 10, "culture": 8, "coffee": 7, "food": 6, "outdoors": 5, "shopping": 5}
CAMPUS = (38.9404, -92.3277)
# Fast-food and big chains: not places people go out to (OSM "brand" tag, plus a few without it)
CHAIN = re.compile(r"(?i)\b(mcdonald|subway|taco bell|wendy|burger king|sonic|arby|kfc|chick-fil-a|starbucks|dunkin|panera|"
                   r"applebee|olive garden|chili's|ihop|denny|culver|domino|pizza hut|papa john|little caesars|jimmy john|"
                   r"qdoba|chipotle|panda express|five guys|raising cane|freddy|steak n shake|cracker barrel|red lobster|"
                   r"buffalo wild wings|hooters|waffle house|scooter's|casey's|dairy queen|jersey mike|firehouse subs)\b")


def norm(s):
    s = re.sub(r"[^a-z0-9&]+", " ", (s or "").lower().replace("'", "").replace("’", "")).strip()
    return re.sub(r"^the ", "", s)


def same_name(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    a, b = a.replace(" ", ""), b.replace(" ", "")
    if a == b:
        return True
    return (len(a) > 6 and a in b) or (len(b) > 6 and b in a)


def osm_places(refresh):
    cache = A.load_json(OSM_CACHE, {})
    if not refresh and cache.get("at") and time.time() - cache["at"] < 7 * 86400:
        return cache["elements"]
    try:
        r = A.requests.post(OVERPASS, data={"data": QUERY}, timeout=90,
                            headers={"User-Agent": "CoMoEvents/1.4 (+https://comoevent.com; free community events map)"})
        r.raise_for_status()
        els = r.json()["elements"]
        A.save_json(OSM_CACHE, {"at": time.time(), "elements": els})
        return els
    except Exception as e:
        print("  overpass failed, using cache:", e)
        return cache.get("elements", [])


def osm_row(el):
    t = el.get("tags") or {}
    name = (t.get("name") or "").strip()
    v = t.get("amenity") or t.get("leisure") or t.get("craft") or t.get("tourism")
    if not name or v not in KIND or CHAIN.search(name) or (t.get("brand") and KIND[v][0] in ("food", "coffee")):
        return None
    lat = el.get("lat") or (el.get("center") or {}).get("lat")
    lng = el.get("lon") or (el.get("center") or {}).get("lon")
    if lat is None:
        return None
    if A.haversine_km((lat, lng), A.DOWNTOWN) > A.RADIUS_KM:
        return None
    street = " ".join(x for x in [t.get("addr:housenumber"), t.get("addr:street")] if x)
    group, _, label = KIND[v]
    # A "restaurant" that is mostly a bar after dark (OSM bar=yes) or a music venue in a theater tag
    if v == "restaurant" and (t.get("bar") == "yes" or re.search(r"(?i)\b(bar|pub|tavern|saloon|taproom)\b", name)):
        group, label = "nightlife", "Bar & grill"
    return {
        "id": "osm-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50],
        "name": name, "category": group, "kind": label,
        "address": (street + ", Columbia, MO") if street else None,
        "lat": round(lat, 6), "lng": round(lng, 6),
        "website": t.get("website") or t.get("contact:website"), "phone": t.get("phone") or t.get("contact:phone"),
        "blurb": None, "imageUrl": None, "tags": (["21+"] if group == "nightlife" else []),
        "source": "osm", "hours": t.get("opening_hours"), "_w": KIND[v][1],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh-osm", action="store_true")
    args = ap.parse_args()
    base = A.load_json(PLACES, {}).get("places", [])
    places = [dict(p) for p in base]
    added = 0
    for el in osm_places(args.refresh_osm):
        row = osm_row(el)
        if not row:
            continue
        here = (row["lat"], row["lng"])
        dup = next((p for p in places if same_name(p["name"], row["name"]) or
                    (A.haversine_km(here, (p["lat"], p["lng"])) < 0.03 and norm(p["name"])[:5] == norm(row["name"])[:5])), None)
        if dup:
            dup.setdefault("kind", row["kind"])
            dup["_w"] = max(dup.get("_w", 0), row["_w"])
            if row.get("hours"):
                dup.setdefault("hours", row["hours"])
            continue
        places.append(row)
        added += 1

    # Signals
    seen = A.load_json(SEEN, {}).get("events", {})
    past = {}
    for ev in seen.values():
        k = norm(ev.get("venue"))
        if k:
            past.setdefault(k, set()).add(norm(ev.get("title")))
    now = dt.datetime.now(A.TZ)
    upcoming = [e for e in A.load_json(EVENTS, {}).get("events", [])]
    ig_handle = {norm(a.get("venue")): a["handle"] for a in A.load_json(IG_ACCOUNTS, {}).get("accounts", []) if a.get("venue")}
    ig_cache = A.load_json(IG_CACHE, {})

    def ig_posts_30d(handle):
        n = 0
        for p in (ig_cache.get(handle) or {}).get("posts") or []:
            try:
                t = dt.datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            except Exception:
                continue
            n += (now - t).days <= 30
        return n

    for p in places:
        k = norm(p["name"])
        titles = set()
        for vk, ts in past.items():
            if same_name(vk, k):
                titles |= ts
        here = (p["lat"], p["lng"])
        # Distinct titles, so a weekly game night counts once. A pin match alone needs the venue name to agree a
        # little too: geocoded addresses share a building with the shop next door.
        up = {norm(e.get("title")) for e in upcoming if same_name(e.get("venue"), p["name"]) or
              (e.get("lat") is not None and A.haversine_km(here, (e["lat"], e["lng"])) < 0.015
               and (not e.get("venue") or norm(e.get("venue"))[:4] == norm(p["name"])[:4]))}
        handle = next((h for vk, h in ig_handle.items() if same_name(vk, p["name"])), None)
        igp = ig_posts_30d(handle) if handle else 0
        d_down = A.haversine_km(here, A.DOWNTOWN)
        d_camp = A.haversine_km(here, CAMPUS)
        walk = 15 * max(0.0, 1 - d_down / 1.2) + 6 * max(0.0, 1 - d_camp / 1.0)
        kind = p.get("_w") or GROUP_WEIGHT.get(p["category"], 5)
        if p["category"] == "nightlife" and not p.get("_w"):
            kind = 14
        late = 4 if re.search(r"(0[0-3]|2[3-4]):\d\d", p.get("hours") or "") else 0
        score = (min(34, 11 * math.log1p(len(titles))) + min(14, 6 * math.log1p(len(up))) + min(10, 3.5 * math.log1p(igp))
                 + kind + walk + late)
        p["score"] = int(round(min(100, score * 1.25)))
        p["eventsSeen"] = len(titles)
        p["upcoming"] = len(up)
        if handle:
            p["instagram"] = handle
        p.pop("_w", None)
    places.sort(key=lambda p: -p["score"])
    for i, p in enumerate(places):
        p["rank"] = i + 1
        p["popular"] = i < 30
    out = {"generatedAt": now.isoformat(timespec="seconds"), "count": len(places),
           "attribution": "Places from Visit Columbia's directory, our own list and © OpenStreetMap contributors (ODbL).",
           "places": places}
    for path in (OUT_WEB, OUT_APP):
        with open(path, "w") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"places2: {len(places)} places ({added} from OpenStreetMap). Top 15:")
    for p in places[:15]:
        print(f"  {p['rank']:>2}. {p['name']} ({p['category']}) score {p['score']}, seen {p['eventsSeen']}, upcoming {p['upcoming']}")


if __name__ == "__main__":
    main()
