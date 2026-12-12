#!/usr/bin/env python3
"""Photos and usual prices per venue, for "Photos from <venue>" and "Usually $5-10 here" in the apps.

Photos come from two places only, both public and both shown with a link back to where they came from:
  1. pictures of past and current events at the venue, as the event's own listing published them
     (kept in feed/cache/venuehistory.json, so a venue's gallery grows run after run), and
  2. the venue's own recent Instagram posts, read through Meta's Business Discovery API by src_instagram
     (feed/cache/instagram.json; those CDN links expire, so they are taken fresh each run, never stored).
Nothing is scraped from Google, Facebook or Instagram pages.

Prices: every event with priceMin/priceMax (aggregate.price_range) adds an observation; a venue with 2+
priced events gets a typical range (medians) for the last 120 days.

Writes docs/venueinfo.json and CoMoEvents/Resources/venueinfo.json. Run after aggregate.py:
  python3 scripts/build_venueinfo.py              # normal run (feed workflow, update-feed.sh)
  python3 scripts/build_venueinfo.py --backfill   # also replay one feed per day from git history
"""
import argparse, datetime as dt, json, os, re, statistics, subprocess, sys, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "feed"))
import aggregate as A   # noqa: E402  (price_range)

EVENTS = os.path.join(ROOT, "feed", "events.json")
VENUES = os.path.join(ROOT, "feed", "venues.json")
IG_ACCOUNTS = os.path.join(ROOT, "feed", "instagram.json")
IG_CACHE = os.path.join(ROOT, "feed", "cache", "instagram.json")
HISTORY = os.path.join(ROOT, "feed", "cache", "venuehistory.json")
OUT_WEB = os.path.join(ROOT, "docs", "venueinfo.json")
OUT_APP = os.path.join(ROOT, "CoMoEvents", "Resources", "venueinfo.json")

KEEP_PHOTOS = 24          # per venue in the history
SHOW_EVENT_PHOTOS = 12    # per venue in the output
SHOW_IG_PHOTOS = 9
PRICE_DAYS = 120


def key(name):
    """Same as the app's VenueInfo.key: SmartSearch.norm without a leading "the"."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9+&]+", " ", s).strip()
    return re.sub(r"^the ", "", s)


def is_generated(url):
    return "/img/gen/" in (url or "")


def load(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default


def absorb(hist, events, today):
    """Adds the events' photos and prices to the history. Returns (photos added, prices added)."""
    np = npr = 0
    for e in events:
        v = (e.get("venue") or "").strip()
        k = key(v)
        if len(k) < 3:
            continue
        h = hist.setdefault(k, {"name": v, "photos": [], "prices": {}})
        h["name"] = v if len(v) >= len(h.get("name") or "") and not v.islower() else h["name"]
        day = (e.get("start") or today)[:10]
        img = e.get("imageUrl")
        if img and not is_generated(img) and not e.get("imageGenerated"):
            title = (e.get("title") or "").strip()
            if not any(p["u"] == img or (p["t"] == title and p["d"] == day) for p in h["photos"]):
                h["photos"].append({"u": img, "t": title[:90], "d": day, "s": e.get("sourceName") or "", "l": e.get("url") or ""})
                np += 1
        lo, hi = e.get("priceMin"), e.get("priceMax")
        if lo is None and "price" in e:     # older feeds had no priceMin: read the text the same way
            r = A.price_range(e.get("price"), f"{e.get('title') or ''}\n{e.get('description') or ''}")
            if r:
                lo, hi = r
        if lo is not None:
            pid = (e.get("title") or "")[:60].lower() + "|" + day
            if pid not in h["prices"]:
                h["prices"][pid] = [lo, hi, day]
                npr += 1
    for h in hist.values():   # newest first, bounded
        h["photos"].sort(key=lambda p: p["d"], reverse=True)
        del h["photos"][KEEP_PHOTOS:]
        if len(h["prices"]) > 80:
            for pid in sorted(h["prices"], key=lambda x: h["prices"][x][2])[:len(h["prices"]) - 80]:
                del h["prices"][pid]
    return np, npr


def backfill(hist, today):
    """One feed per day from git history (the last commit of each day)."""
    log = subprocess.run(["git", "-C", ROOT, "log", "--format=%H %ad", "--date=short", "--", "feed/events.json"],
                         capture_output=True, text=True, check=True).stdout.split("\n")
    by_day = {}
    for line in log:
        if line.strip():
            sha, day = line.split()
            by_day.setdefault(day, sha)     # git log is newest first: first seen = last of that day
    for day in sorted(by_day):
        raw = subprocess.run(["git", "-C", ROOT, "show", f"{by_day[day]}:feed/events.json"], capture_output=True).stdout
        try:
            events = json.loads(raw).get("events", [])
        except Exception:
            continue
        np, npr = absorb(hist, events, today)
        print(f"  backfill {day}: +{np} photos, +{npr} prices")


def price_summary(prices, today):
    cutoff = (today - dt.timedelta(days=PRICE_DAYS)).isoformat()
    rows = [p for p in prices.values() if p[2] >= cutoff]
    if len(rows) < 2:
        return None
    paid = [p for p in rows if p[1] > 0]
    free = len(rows) - len(paid)
    out = {"n": len(rows), "free": free}
    if paid:
        # Whole dollars: a median of $2 and $13.40 tickets reads better as "$8" than "$7.70".
        lo = statistics.median(p[0] for p in paid)
        hi = statistics.median(p[1] for p in paid)
        out["lo"] = 0 if lo <= 0 else max(1, int(lo + 0.5))
        out["hi"] = max(out["lo"], int(hi + 0.5))
        out["min"] = min(p[0] for p in paid)
        out["max"] = max(p[1] for p in paid)
    return out


def ig_photos(accounts, cache):
    """venue key -> photos from the venue's own Instagram (newest first)."""
    out = {}
    for a in accounts:
        if a.get("kind") == "org" or not a.get("venue"):
            continue
        posts = (cache.get(a["handle"]) or {}).get("posts") or []
        pics = []
        for p in posts:
            u = p.get("thumbnail_url") if p.get("media_type") == "VIDEO" else p.get("media_url")
            if not u:
                continue
            cap = (p.get("caption") or "").strip().split("\n")[0]
            pics.append({"u": u, "t": cap[:90], "d": (p.get("timestamp") or "")[:10], "s": "Instagram",
                         "l": p.get("permalink") or f"https://www.instagram.com/{a['handle']}/", "h": a["handle"]})
            if len(pics) >= SHOW_IG_PHOTOS:
                break
        if pics:
            out[key(a["venue"])] = (a["handle"], pics)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true")
    args = ap.parse_args()
    today = dt.date.today()
    hist = load(HISTORY, {})
    if args.backfill:
        backfill(hist, today.isoformat())
    feed = load(EVENTS, {})
    events = feed.get("events", [])
    np, npr = absorb(hist, events, today.isoformat())
    # Current events' generated covers are skipped above; their real photos (p-*.webp resized copies)
    # live only while the event is in the feed, so they are added to the output but not the history.
    live = {}
    for e in events:
        img = e.get("imageUrl") or ""
        if "/img/gen/p-" in img:
            live.setdefault(key(e.get("venue")), []).append({"u": img, "t": (e.get("title") or "")[:90], "d": e["start"][:10],
                                                             "s": e.get("sourceName") or "", "l": e.get("url") or ""})
    json.dump(hist, open(HISTORY, "w"), ensure_ascii=False, indent=0, sort_keys=True)

    ig = ig_photos(load(IG_ACCOUNTS, {}).get("accounts", []), load(IG_CACHE, {}))
    venues = {}
    for k, h in hist.items():
        photos = []
        seen = set()
        for p in live.get(k, []) + h["photos"]:
            # One picture per repeating event: the weekly "Trivia Night" flyer once, not ten times.
            t = re.sub(r"\W+", " ", p["t"].lower()).strip()
            if p["u"] in seen or t in seen:
                continue
            seen.update({p["u"], t})
            photos.append(p)
            if len(photos) >= SHOW_EVENT_PHOTOS:
                break
        row = {"name": h["name"]}
        if photos:
            row["photos"] = photos
        pr = price_summary(h["prices"], today)
        if pr:
            row["price"] = pr
        if k in ig:
            row["instagram"], row["ig"] = ig[k]
        if len(row) > 1:
            venues[k] = row
    for k, (handle, pics) in ig.items():
        if k not in venues:
            name = next((a["venue"] for a in load(IG_ACCOUNTS, {}).get("accounts", []) if a.get("handle") == handle), k)
            venues[k] = {"name": name, "instagram": handle, "ig": pics}
    # Other spellings of a venue (feed/venues.json aliases) point at the same row.
    alias = {}
    for vname, row in load(VENUES, {}).items():
        vk = key(vname)
        for a in row.get("aliases") or []:
            ak = key(a)
            if ak != vk and vk in venues and ak not in venues:
                alias[ak] = vk
    out = {"generatedAt": dt.datetime.now(A.TZ).isoformat(timespec="seconds"), "venues": venues, "alias": alias}
    for path in (OUT_WEB, OUT_APP):
        with open(path, "w") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    withp = sum(1 for v in venues.values() if v.get("photos") or v.get("ig"))
    withpr = sum(1 for v in venues.values() if v.get("price"))
    print(f"venueinfo: {len(venues)} venues, {withp} with photos, {withpr} with a usual price "
          f"(+{np} photos, +{npr} prices this run), {os.path.getsize(OUT_WEB) // 1024} KB")


if __name__ == "__main__":
    main()
