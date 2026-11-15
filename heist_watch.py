#!/usr/bin/env python3
"""Watch for the Show's approved device code; exchange + plant it.

Loop (bounded): pull the newest Silk /o/oauth2/token poll body from the
ytv_logs volume, exchange that code from this machine's context (Google
accepts desktop-context exchanges it refuses for the Show), and on success
plant Google's token JSON at the delivery hatch. The Show's next poll then
receives a valid session.
"""
import base64
import subprocess
import sys
import time

HYADES = "/Users/djbclark/.agents/skills/hyades-docker/scripts/hyades"
GATE = "Cookie: ytvgate=kafkakafka110"
CID = "861556708454-d6dlm3lh05idd8npek18k6be8ba3oc68.apps.googleusercontent.com"
SEC = "SboVhoG9s0rNafixCSGGKXAT"
END = time.time() + 30 * 60


def sh(cmd):
    out = subprocess.run(["bash", "-c", cmd], capture_output=True,
                         text=True, timeout=90)
    return out.stdout


def newest_code_v2():
    raw = sh(HYADES + " tmprun 'grep \"mask400\" /mnt/ytv_logs/req.log "
             "| tail -1'").replace("\\x22", '"')
    import re
    m = re.search(r'"code":"([^"]+)"', raw)
    return m.group(1) if m else None


def exchange(code):
    import json
    import urllib.request
    body = json.dumps({
        "client_id": CID, "client_secret": SEC, "code": code,
        "grant_type": "http://oauth.net/grant_type/device/1.0"}).encode()
    req = urllib.request.Request(
        "http://ytv.sipb.cloud:33733/o/oauth2/token", data=body,
        headers={"Content-Type": "application/json", "Cookie": GATE})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def plant(tokens):
    b64 = base64.b64encode(tokens).decode()
    sh(HYADES + " tmprun 'mkdir -p /mnt/ytv_tokens && echo " + b64 +
       " | base64 -d > /mnt/ytv_tokens/response.json && "
       "wc -c /mnt/ytv_tokens/response.json'")


def main():
    seen = None
    attempts = 0
    while time.time() < END:
        code = newest_code_v2()
        if code and code != seen:
            seen = code
            attempts += 1
            status, data = exchange(code)
            try:
                parsed = json.loads(data)
            except Exception:
                parsed = {}
            if parsed.get("access_token"):
                plant(data)
                print("SUCCESS: tokens exchanged (%d bytes) and planted; "
                      "code %s..." % (len(data), code[:16]), flush=True)
                return
            print("attempt %d: code %s... -> %s"
                  % (attempts, code[:16],
                     parsed.get("error", status)), flush=True)
        time.sleep(15)
    print("TIMEOUT after 30 min without an approved code", flush=True)


if __name__ == "__main__":
    sys.exit(main())
