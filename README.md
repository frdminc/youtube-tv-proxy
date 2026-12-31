# youtube-tv-proxy

**YTV: The YouTube LeanBack hack - Cast to your Echo Show (or maybe anything, try it and let me know!)**

Makes YouTube's Leanback TV web app (`youtube.com/tv`) usable from any
browser — built for the Echo Show 8 (3rd gen, "rhodes"), whose Fire OS has
ADB/sideload patched out, via its Silk browser. Primary goal: cast from the
phone ("Add a device" + TV code) and play the video on the Show.

**Installing your own copy: [docs/INSTALL.md](docs/INSTALL.md)** (about 20
minutes: `YTV_HOST`, `YTV_IMAGE`, `YTV_VM`, `./build.sh`, `hyades create`).

**URL (the author's deployment): `https://ytv.sipb.cloud:33733/tv`** — HTTPS with a self-signed cert
(users cannot mint `*.sipb.cloud` certs; the edge owns them on 443 only). Silk
keeps a stored exception for that exact certificate, so `app/cert.pem` and
`app/key.pem` must never be regenerated casually.

One-time gate: open `/gate`, log in as user `ytv` with the password stored in
`.gate_password` (repo root on the build machine, gitignored, mode 0600; it is
not in this README or in git), continue; the year-long cookie carries every
later request, including the app's XHR.

## For other SIPB members

You need a Hyades account, a registry you can push to, and an hour. Follow
[docs/INSTALL.md](docs/INSTALL.md): pick a `YTV_HOST` (`anything.sipb.cloud:PORT`
works because of wildcard DNS), run `./build.sh`, `hyades create`, set
`exposeports` and `envs`, and sign in at `/gate`. Use a throwaway Google
account if you do not trust a datacenter IP with your main one.

## What is specific to djbclark

Defaults in `proxy.py`, `build.sh` and `app/start.sh` are my deployment:
host `ytv.sipb.cloud:33733`, image `ghcr.io/frdminc/youtube-tv-proxy`,
microVM `djbclark-ytv`. Override them with `YTV_HOST`, `YTV_IMAGE` and
`YTV_VM`. The gate password and certificate are mine and are not in the
repository; `build.sh` makes yours (or pass them via runtime environment
variables when running the public `ghcr.io/frdminc/youtube-tv-proxy` image).

## Architecture (2026-11-21: Caddy h2 front + Python stdlib proxy)

Two processes in the image on Hyades microVM `djbclark-ytv`
(`exposeports: [33733]`), started by `app/start.sh`:

- **Caddy** (static binary, `app/Caddyfile`) terminates TLS on 33733 with the
  self-signed cert, ALPN `h2` + `http/1.1`, and reverse-proxies to proxy.py on
  `127.0.0.1:33734` with `flush_interval -1` (no response buffering), no
  request buffering, 600 s upstream timeouts, WebSocket upgrades passed and
  `X-Forwarded-For` set. **Why it exists:** Chromium refuses a
  streaming-body `fetch` (the SABR `initplayback` POST) unless the connection
  is HTTP/2; the stdlib TLS listener only speaks HTTP/1.1 and the POST died
  with `net::ERR_ALPN_NEGOTIATION_FAILED`.
- **`app/proxy.py`** (stdlib only) with `TLS=0 PORT=33734 BIND=127.0.0.1
  PUBLIC_SCHEME=https` behind Caddy. It still runs standalone (`TLS=1` = its
  own HTTPS on 33733, `TLS=0` = plain HTTP) for local tests.

proxy.py features:

- **Cookie gate**: basic auth only at `/gate` → year-long `ytvgate` cookie
  whose value is HMAC-SHA256(cookie secret, constant label); no secret is
  in the source. Fails closed: if the hash or secret file is missing, `/gate`
  answers 503 and the gate check refuses every cookie. Basic-auth-on-every-
  request broke Silk (TV browsers don't attach cached credentials to XHR).
- **TV UA + rewrites**: upstream requests carry a Tizen UA and
  `Host: www.youtube.com`; bodies get `www.youtube.com` → our origin,
  googlevideo URLs → `/gv/<host>/...`. The public scheme must match what the
  browser sees (https), or rewritten URLs are blocked as mixed content.
- **`/gv/` media relay**: signed `videoplayback` URLs are IP-bound to their
  minting context; the app's API traffic mints them via Hyades, so the media
  must also be fetched from Hyades. Same trick Invidious' `local=true` uses.
  SABR/UMP stream hosts that arrive base64-packed are invisible to body
  rewrites — `shim.js` (injected at `<head>` of the app HTML) patches the
  page's `fetch`/XHR/WebSocket to reroute googlevideo and youtube Lounge
  requests to `/gv/` and `/ws/` (WebSocket tunnel with a youtube Origin).
- **Cookie re-flagging**: every `Set-Cookie` → no `Secure`, `SameSite=Lax`.
- **OAuth device-flow assist**: the Show signs in natively. The proxy still
  masks upstream 400s on the token poll as `authorization_pending` so the
  app keeps polling, and serves a planted `/mnt/ytv_tokens/response.json` if
  present. (The old "token heist" script is gone: the Show signs in on its
  own now.)
- **Real client IP**: logged from `X-Forwarded-For`, trusted only when the
  TCP peer is loopback (i.e. Caddy).
- **Logs**: `ytv_logs` volume (`req.log`). Read via
  `hyades tmprun 'tail /mnt/ytv_logs/req.log'`.

## Status

- **Working**: browse, search, sign-in, lounge TV-code pairing (phone sees
  the Show), guest mode.
- **Playback** (2026-11-21): the player API returns status OK with the SABR
  config; the failures were first mixed content (http-scheme rewrites on an
  https page) and then ALPN/HTTP2 (above). With the Caddy front, headless
  Chrome on a local copy gets HTTP 200 on the `initplayback` POST over h2
  and `<video>.currentTime` advances. Confirmed on the Show (2026-11-21):
  phone cast plays video (`videoplayback` 200s from the Show in the log). Cosmetic: icons
  rendered as boxes on Silk until the font relay (see Known cosmetic issues).

## Build and deploy

```bash
./build.sh                                        # image: python:3.12-alpine + app + static Caddy, push
~/.agents/skills/hyades-docker/scripts/hyades update djbclark-ytv
python3 -B -m unittest discover -s tests          # unit tests (stdlib)
```

Settings for another deployment: `YTV_HOST` (public `host[:port]`, build time
for the certificate and in the microVM's `envs` at run time), `YTV_IMAGE`,
`YTV_VM` and `YTV_CERT_IP`; defaults are the author's. See
[docs/INSTALL.md](docs/INSTALL.md).

Caddy comes from the official `caddy:2.11.9` image (static linux/amd64
binary, pinned by digest, checked by sha256) and lands in `/usr/local/bin`,
not in `app/`. Entrypoint `/bin/sh /app/start.sh`.

Commits publish via `git -C ~/src/youtube-tv-proxy push origin master`
(`https://github.com/frdminc/youtube-tv-proxy`). GitHub Actions
(`.github/workflows/ci.yml`) runs unit tests, secret scanning, and full OCI
container builds + HTTP/2 smoke tests (including secret-backed verification
against GitHub Actions secrets `YTV_GATE_PASSWORD`, `YTV_GATE_HASH`,
`YTV_GATE_SECRET`, `YTV_TLS_CERT`, `YTV_TLS_KEY`), and publishes a secret-free
image (`YTV_BAKE_SECRETS=0`) to `ghcr.io/frdminc/youtube-tv-proxy:latest`
(configure at runtime with `YTV_GATE_HASH_VAL` or `YTV_GATE_PASSWORD`,
`YTV_GATE_SECRET_VAL`, `YTV_TLS_CERT_PEM`, and `YTV_TLS_KEY_PEM`).
Config: `ports: {}`, `exposeports: [33733]`, volumes `ytv_logs`, `ytv_tokens`.
Gotchas: `hyades restart` does not re-pull (use `update`); the exposed port
reaches the app on a console-remapped internal port; account quota is 10
microVMs; `crane mutate` takes CSV lists
for `--entrypoint`/`--cmd` and cannot clear a base CMD.

## Debugging playback on a new device

`shim.js` (injected in the TV page) sends page errors, `<video>` errors,
`/gv/` fetch results and a capability snapshot (MediaSource codecs, streams,
user agent) to `POST /__dbg`; the proxy logs them as `DBG …` lines (gate
cookie required, tokens redacted, 250 beacons per page load). The full YouTube
playback-error query (`/api/stats/qoe`) is logged as `QOE …`. Read them:
`hyades tmprun 'grep -a " DBG \| QOE \| PLAYER " /mnt/ytv_logs/req.log | tail -40'`.

**Known intermittent failure.** Roughly half of the loads on the Echo Show 8
fail: the player gets `status=OK` from `/youtubei/v1/player`, never requests
any media, buffers about 10 s and shows "Something went wrong". An analysis of
the player code and the logs (2026-11-21, not yet proven) found the split is
the route the player takes, not attestation:

- Working loads use the **Onesie** route: an encrypted POST to
  `<googlevideo host>/initplayback` returns the player response and the first
  media in one reply, so playback starts.
- Failing loads use the **plain** `/youtubei/v1/player` route (the player
  retries it three times, 5 s apart, then errors at about 12 s) and never
  produce a media request through the proxy.
- `/tv_config` always offers `onesieHotConfig`, so the choice is made on the
  client or by YouTube (an A/B on their side), not by anything the proxy
  strips. **Do not strip `onesieHotConfig`**: tried 2026-11-21, the app reads
  it without a check (`TypeError: Cannot read properties of undefined
  (reading 'baseUrl')`) and the player page stays blank.
- Attestation (`www.google.com/js/th/…`, `jnn-pa.googleapis.com/…/Waa/GenerateIT`)
  happens at page load on both routes; it is a correlate, not the gate.

The proxy now leaves `googlevideo` URLs in `/youtubei/v1/player` responses
untouched (the shim reroutes them at request time; `YTV_REWRITE_PLAYER_GV=1`
or `/__mode?gv=1` restores the old rewrite). One plain-route load (2026-11-21
15:43Z, after a failed Onesie request) played with the URLs untouched, so
there is one sample, not a measured rate (issue #1 collects more). Read a failing load from the log: `TVCFG`,
`PLAYER … keep_gv=… ctx=…`, `DBG PROBE` (status, size and route of
`/player` and `/tv_config`), `DBG PLAYERDBG` (the player's own debug text at
1.5 s and 9 s) and `DBG FONT-RES` / `FONTS` (icon font loading).

**Known cosmetic issues on the Show.** The control icons rendered as empty
boxes: the app's `@font-face` rules load `YouTubeIcons…` and `YTSans` from
`www.gstatic.com`, whose CORS header allows only `https://www.youtube.com`, so a
page on our origin refuses them (`DBG FONTS` showed `error`). The proxy now
rewrites those URLs to `/gst/ytlr/fonts/<file>` and relays them itself (strict
filename allowlist, cached in memory, no client headers sent upstream). Check
`DBG FONTS` after a load: the icon fonts should say `loaded`. The URL bar
shows a red ✕ because the certificate is self-signed (issuer equals subject).
YouTube's own "NO DEBUG ACCESS DOMAIN=…" label at the lower left is part of its
web app, not ours.

## Gate password and rotation

`build.sh` calls `gate_init.py`, which creates what is missing and prints
nothing (an existing `.gate_password` is kept, so you may write a short
memorable one by hand and re-run `./build.sh`: only the hash changes and
issued cookies stay valid): `.gate_password` (random, mode 0600), `app/gate_hash.txt` (sha256 of
it, used for `/gate` basic auth) and `app/gate_secret.txt` (random cookie
secret). All are gitignored and baked into the image. To rotate, run
`GATE_ROTATE=1 ./build.sh` and `hyades update djbclark-ytv`: that issues a
new password **and** a new cookie secret, so every device must pass `/gate`
again. The previous password (which equalled the cookie value and sat in this
README and in `proxy.py`) is gone from the working tree but remains in git
history; it is retired, not secret.

## Security notes

- Client IPs: the exposed port showed NAT'd host addresses (18.25.134.227) for
  some vantages and real client IPs (74.104.165.178) for others —
  inconsistent; the gate (not an IP allowlist) is the access control.
- **The logs are sensitive.** Past `req.log` contents include OAuth tokens
  and `Cookie` headers (nginx-era logging, and the first 300-400 bytes of AUTH
  request/response bodies from the proxy). The proxy now cuts logged AUTH
  bodies to 40 bytes and redacts `access_token`/`refresh_token` (and
  `id_token`, `client_secret`, `device_code`, `loungeIdToken`) values, but
  treat the `ytv_logs` volume as secret and purge old `req.log` files.
- The proxy relays Google traffic: the signed-in Show's Bearer token passes
  through it by design, and the Show's cookies are forwarded to Google.
  Pairing itself is phone ↔ Google; the lounge token is YouTube-scoped.
- `/gv/` is not behind the cookie gate (googlevideo.com hosts only).

## Ops gotcha: DNS wedge after deploy (2026-11-16)

If `/tv` hangs 30 s+ while `/healthz` responds instantly, the microVM's DNS
forwarder (pasta) wedged during the `hyades update` restart. A second
`hyades restart djbclark-ytv` unwedges it. Signature: healthz instant,
everything upstream-dependent hangs until the 600 s upstream timeout.
