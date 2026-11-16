# youtube-tv-proxy

Makes YouTube's Leanback TV web app (`youtube.com/tv`) usable from any
browser — built for the Echo Show 8 (3rd gen, "rhodes"), whose Fire OS has
ADB/sideload patched out, via its Silk browser.

**URL: `http://ytv.sipb.cloud:33733/tv`** (plain HTTP — users cannot mint
`*.sipb.cloud` TLS certs; the edge owns them on 443 only). One-time gate:
open `/gate`, log in `ytv` / `kafkakafka110`, continue; the year-long cookie
carries every later request, including the app's XHR.

## Architecture (2026-11-15: Python stdlib proxy, nginx retired)

`app/proxy.py` (~350 lines, stdlib only) on Hyades microVM `djbclark-ytv`
(`exposeports: [33733]`, container listens 33733 directly):

- **Cookie gate**: basic auth only at `/gate` → year-long `ytvgate` cookie.
  Basic-auth-on-every-request broke Silk (TV browsers don't attach cached
  credentials to XHR) — the cookie is what every browser does send.
- **TV UA + rewrites**: upstream requests carry a Tizen UA and
  `Host: www.youtube.com`; bodies get `www.youtube.com` → our origin,
  googlevideo URLs → `/gv/<host>/...`.
- **`/gv/` media relay**: signed `videoplayback` URLs are IP-bound to their
  minting context; the app's API traffic mints them via Hyades, so the
  media must also be fetched from Hyades. Same trick Invidious' `local=true`
  uses. SABR/UMP stream hosts that arrive base64-packed are invisible to
  body rewrites — `shim.js` (injected at `<head>` of the app HTML) patches
  the page's `fetch`/`XHR` to reroute any googlevideo request to `/gv/`.
- **Cookie re-flagging**: every `Set-Cookie` → `nosecure, SameSite=Lax`,
  because browsers drop `Secure` cookies on an http origin (that was the
  sign-in loop).
- **OAuth device-flow assist**: the Show's token polls get 400s from Google
  that identical desktop-context polls never see (post-2026-03 device-flow
  hardening; suspected context binding). The proxy masks those 400s as
  `authorization_pending` so the app keeps polling instead of dying — and a
  "token heist" completes the flow: with the QR up and phone-approved,
  exchange the code from a desktop context (Google accepts that), then plant
  Google's token JSON at `/mnt/ytv_tokens/response.json` in the `ytv_tokens`
  volume; the app's next poll receives it and signs in. `heist_watch.py`
  automates the watch→exchange→plant loop (30 min window). Delete
  `response.json` after delivery — a stale one would poison the app's token
  refresh.
- **Logs**: `ytv_logs` volume (`req.log` with bodies/UAs, `err.log` info).
  Read via `hyades tmprun 'tail /mnt/ytv_logs/req.log'`. (journald does not
  capture nginx/python stdout here; the stock nginx image symlinks its log
  files to stdout — fresh filenames land as real files.)

## Status

- **Working**: browse, search, sign-in (via the heist procedure above —
  re-runnable any time the session lapses), guest mode.
- **Open**: video playback — Google's player API withholds the SABR config
  from proxied contexts (`UNPLAYABLE`/"page needs to be reloaded"), a
  bot-integrity wall on the TVHTML5 client that text-rewriting cannot cross.
  Remaining paths: Kira-style server-side SABR handshake, or PO-token
  (BotGuard) acquisition — heavy, moving-target work. Cosmetic: some icons
  render as X-boxes on Silk (sprite/WebP handling).
- "Link with TV code" (optional phone-as-remote Lounge pairing) idles at
  Loading; its calls never fire. Not needed for watching.

## Build and deploy

```bash
./build.sh                                        # crane-append onto python:3.12-alpine, push
~/src/sipb-agent-skills/skills/hyades-docker/scripts/hyades update djbclark-ytv
```

Commits publish via `git-forgejo -C ~/src/youtube-tv-proxy push origin master`.
Config: `ports: {}`, `exposeports: [33733]`, volumes `ytv_logs`, `ytv_tokens`.
Gotchas: `hyades restart` does not re-pull (use `update`); the exposed port
reaches the app on a console-remapped internal port; account quota is
10 microVMs (`get` was retired to make room).

## Security notes

- Client IPs: the exposed port showed NAT'd host addresses (18.25.134.227)
  for some vantages and real client IPs (74.104.165.178) for others —
  inconsistent; the gate (not an IP allowlist) is the access control. The
  nginx-era allowlist is retired with nginx.
- Basic-auth password is djbclark's (`kafkakafka110`, 2026-11-15); it is
  baked as a sha256 hash, gitignored.
- No Google-account exposure via the proxy itself: pairing is
  phone ↔ Google; cookies live client-side; the lounge token is
  YouTube-scoped. The heist procedure handles one device's session at a
  time and its tokens transit the operator's machine by design.

## Ops gotcha: DNS wedge after deploy (2026-11-16)

If `/tv` hangs 30 s+ while `/healthz` responds instantly, the microVM's DNS
forwarder (pasta) wedged during the `hyades update` restart. A second
`hyades restart djbclark-ytv` unwedges it. Signature: healthz instant,
everything upstream-dependent hangs until the 600 s upstream timeout.
