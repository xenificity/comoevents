#!/usr/bin/env python3
"""Check which Instagram accounts the feed can read (Business/Creator only) and what events it would pull.
Runs in GitHub Actions ("Instagram probe" workflow) where the IG_TOKEN secret lives; prints a report, changes nothing.
  python3 scripts/instagram_probe.py socialroomcomo kcou881 ...      (or --file handles.txt, one per line)
"""
import datetime as dt, importlib.util, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("agg", os.path.join(HERE, "..", "feed", "aggregate.py"))
agg = importlib.util.module_from_spec(spec); spec.loader.exec_module(agg)

args = sys.argv[1:]
if args[:1] == ["--dry-run"]:
    # Run the real reader on an accounts file and list the events it would add (nothing is written).
    path = args[1]
    agg._ig_accounts = lambda: json.load(open(path)).get("accounts", [])
    evs = agg.src_instagram(60)
    lines = ["| date | event | place | account |", "|---|---|---|---|"]
    for e in sorted(evs, key=lambda e: e["start"]):
        acct = (e.get("description") or "").rsplit("(from @", 1)[-1].split(" ")[0]
        lines.append(f"| {e['start'][:16].replace('T', ' ')} | {e['title']} | {e.get('venue') or ''} | @{acct} |")
        print(e["start"][:16], "|", e["title"], "|", e.get("venue"), "|", acct)
    report = "\n".join(lines)
    print(f"\n{len(evs)} events")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(f"## Dry run: {len(evs)} events\n\n" + report + "\n")
    sys.exit(0)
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
