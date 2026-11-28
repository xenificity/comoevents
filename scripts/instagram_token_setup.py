#!/usr/bin/env python3
"""Turn a short-lived Graph API Explorer token into a never-expiring Facebook Page token for the CoMo Events Page
and save it as the IG_TOKEN GitHub secret (read by src_instagram in feed/aggregate.py).

Run it yourself:  python3 scripts/instagram_token_setup.py
It asks for two things (typing is hidden, nothing is printed or saved to disk):
  1. The token from Graph API Explorer (app "CoMo Events Feed", the "Copy Token" button).
  2. The App Secret from developers.facebook.com > CoMo Events Feed > App settings > Basic > App secret > Show.
Needs the GitHub CLI signed in (gh auth status).
"""
import getpass, subprocess, sys
import requests

APP_ID = "1861177014910128"           # Meta app "CoMo Events Feed"
PAGE_ID = "1410430142161289"          # Facebook Page "CoMo Events"
IG_USER_ID = "17841421971247090"      # @como.event
REPO = "xenificity/comoevents"
G = "https://graph.facebook.com/v27.0"


def fail(msg):
    print("Stopped:", msg)
    sys.exit(1)


def call(path, token=None, **params):
    headers = {"Authorization": "OAuth " + token} if token else {}
    r = requests.get(G + path, params=params, headers=headers, timeout=30)
    data = r.json()
    if r.status_code != 200 or "error" in data:
        err = data.get("error", {})
        fail(f"Meta said: {err.get('message', r.status_code)}")   # Meta's message never contains the token
    return data


short = getpass.getpass("1/2 Paste the Graph API Explorer token (hidden), then Enter: ").strip()
secret = getpass.getpass("2/2 Paste the App Secret (hidden), then Enter: ").strip()
if not short or not secret:
    fail("both values are needed")

# 1. short-lived user token -> long-lived (60-day) user token
long_user = call("/oauth/access_token", grant_type="fb_exchange_token", client_id=APP_ID,
                 client_secret=secret, fb_exchange_token=short)["access_token"]
print("ok  long-lived user token")

# 2. the Page token taken from a long-lived user token does not expire
pages = call("/me/accounts", long_user, fields="id,name,access_token").get("data", [])
page = next((p for p in pages if p["id"] == PAGE_ID), None)
if not page:
    fail("the CoMo Events Page was not in the token. Generate the Explorer token again and tick the Page.")
page_token = page["access_token"]
print("ok  Page token for", page["name"])

# 3. check it can read another business account, and when it expires
test = call(f"/{IG_USER_ID}", page_token, fields="business_discovery.username(socialroomcomo){username,media_count}")
bd = test.get("business_discovery", {})
print(f"ok  can read @{bd.get('username')} ({bd.get('media_count')} posts)")
info = call("/debug_token", f"{APP_ID}|{secret}", input_token=page_token).get("data", {})
exp = info.get("expires_at")
print("ok  token expires:", "never" if not exp else exp)

# 4. save it as a GitHub secret (sent on stdin, never on the command line)
r = subprocess.run(["gh", "secret", "set", "IG_TOKEN", "-R", REPO], input=page_token, text=True,
                   capture_output=True)
if r.returncode != 0:
    fail("gh secret set failed: " + r.stderr.strip()[:200])
print("ok  saved as GitHub secret IG_TOKEN in", REPO)
print("Done. The next feed run reads Instagram.")
