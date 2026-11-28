#!/usr/bin/env python3
"""Check which Instagram accounts the feed can read (Business/Creator only) and what events it would pull.
Runs in GitHub Actions ("Instagram probe" workflow) where the IG_TOKEN secret lives; prints a report, changes nothing.
  python3 scripts/instagram_probe.py socialroomcomo kcou881 ...      (or --file handles.txt, one per line)
"""
import datetime as dt, importlib.util, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("agg", os.path.join(HERE, "..", "feed", "aggregate.py"))
agg = importlib.util.module_from_spec(spec); spec.loader.exec_module(agg)

args = sys.argv[1:]
if args[:1] == ["--file"]:
    args = [l.strip().lstrip("@") for l in open(args[1]) if l.strip() and not l.startswith("#")]
token = os.environ.get("IG_TOKEN")
if not token:
    sys.exit("IG_TOKEN is not set")
now = dt.datetime.now(agg.TZ)
lines = ["| account | readable | posts (21 d) | last post | events it would add |", "|---|---|---|---|---|"]
for h in args:
    h = h.strip().lstrip("@").split("/")[-1]
    try:
        posts = agg.ig_fetch(h, token, limit=25)
    except Exception as e:
        lines.append(f"| @{h} | no: {str(e)[:70]} | | | |")
        print(f"@{h}: NOT readable ({e})")
        continue
    recent = [p for p in posts if (now - dt.datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z")).days <= 21]
    last = posts[0]["timestamp"][:10] if posts else "-"
    found = []
    for p in recent:
        posted = dt.datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(agg.TZ)
        cap = p.get("caption") or ""
        ds, shut, hm = agg.ig_nights(cap, posted)
        if not ds:
            continue
        t, pl = agg.ig_title(cap), agg.ig_place(cap)
        found.append(f"{ds[0]:%m-%d} {t or '(no title)'} @ {pl[0] if pl else '(no place)'}")
    lines.append(f"| @{h} | yes | {len(recent)} | {last} | {len(found)}: " + "; ".join(found[:4]).replace("|", "/") + " |")
    print(f"@{h}: readable, {len(recent)} recent posts, last {last}")
    for f in found[:8]:
        print("    ", f)
report = "\n".join(lines)
print("\n" + report)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    open(os.environ["GITHUB_STEP_SUMMARY"], "a").write("## Instagram probe\n\n" + report + "\n")
