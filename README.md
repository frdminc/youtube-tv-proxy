# youtube-tv-proxy

Reverse proxy that makes YouTube's Leanback TV web app (`youtube.com/tv`)
usable from any browser — built for the Echo Show 8 (3rd gen), whose Fire OS
has ADB/sideload patched out, via its Silk browser.

Deployed on Hyades as microVM `djbclark-ytv`:
`https://ytv.sipb.cloud` → container port 8080 → `https://www.youtube.com`.

## Status (2026-11-14)

Deployed and validated end-to-end:

- TV UA rewrite confirmed server-side (TV-specific cookies served through a
  desktop-UA client; `www.youtube.com` fully rewritten in bodies).
- Allowlist works: the Caddy edge's `X-Forwarded-For` is restored via
  `ngx_http_realip_module` (`/echo` shows the real client address), and only
  two ranges are allowed: `18.0.0.0/11` (MIT campus — djbclark's Mac egresses
  via a MITnet tailscale exit node; whois of 18.25.134.227) and `74.96.0.0/12`
  (Verizon Business VIS-BLOCK — the home Wi-Fi ISP the Echo Show 8 egresses
  from; whois of 74.104.165.178). MITnet-wide (18.0.0.0/8) was considered and
  deliberately scratched.
- Leanback SPA boots, renders, and issues real Lounge pairing codes via
  `yt.be/activate` (left un-rewritten on purpose — must stay true on the
  phone side). "Watch as guest" also offered by the app.
- `nginx -t` clean via the remote podman host; startup log warning-free
  (`text/html` dropped from `sub_filter_types` — implicit there).

Known unknowns, testable only on the device: Silk Widevine/EME for DRM'd
streams; googlevideo IP-binding to the proxy egress (API via MIT, video
fetch from home).

## How it works

YouTube serves the TV UI purely on the incoming `User-Agent`, so nginx rewrites
the UA to a Tizen smart-TV string server-side; the client needs no extension or
desktop-mode toggle. Everything else keeps the proxy origin coherent:

- `proxy_redirect` rewrites Location headers back to our host.
- `proxy_cookie_domain` rewrites `.youtube.com` cookie domains to ours.
- `sub_filter` rewrites absolute/protocol-relative/bare `www.youtube.com`
  strings in HTML/JS/JSON so scripts and API calls stay on the proxy.
- CSP / X-Frame-Options / HSTS / Alt-Svc written for youtube.com are stripped.
- Upstream is fetched with `Accept-Encoding: identity` so `sub_filter` can
  match; responses are gzipped to the client by nginx.

Video streams never pass through the proxy: the Leanback player fetches them
directly from `*.googlevideo.com`. The proxy carries only HTML/JS/API traffic.

Deliberately not rewritten: bare `youtube.com` strings — the on-screen
`youtube.com/activate` pairing instructions must stay valid for the phone side.

## Security

- **Allowlist is spoof-proof** (verified 2026-11-14): the Caddy edge replaces
  client-supplied `X-Forwarded-For` with the real client address — forged
  headers (in-range, out-of-range, chained) all still resolve to the real IP
  in `/echo`, so the allowlist (`18.0.0.0/11`, `74.96.0.0/12`) cannot be
  bypassed by header forgery.
- **No Google-account exposure**: the proxy is a dumb pipe. Signing in pairs
  phone ↔ Google directly (`yt.be/activate`); credentials never transit the
  proxy, and the resulting lounge token is YouTube-scoped — not Gmail/Drive.
  Session cookies live in the client browser (domains rewritten to
  `ytv.sipb.cloud`), never on the proxy; nginx access logs record the request
  line only, not Cookie headers. A stranger admitted by the IP filter gets
  their own guest session — they cannot reach anyone else's.
- Basic auth deliberately omitted (djbclark: "IP address ranges would be
  enough"); trivial to add (`auth_basic`) if MIT-wide freeloading matters.

## Build and deploy

```bash
./build.sh                                        # crane-append layer, push to forgejo.mit.edu
~/src/sipb-agent-skills/skills/hyades-docker/scripts/hyades update djbclark-ytv
```

Commits publish via `git-forgejo -C ~/src/youtube-tv-proxy push origin master`
(`git-commit-own` commits but its plain `git push` cannot authenticate by design).
First-time creation was:
`hyades create djbclark-ytv forgejo.mit.edu/djbclark/youtube-tv-proxy 8080 && hyades start djbclark-ytv`
— note the account's 10-microVM quota; `get` was retired (with its volumes) to make room.

Naming and the deploy gotcha learned 2026-11-14:

- Public subdomain is `ytv.sipb.cloud` (ports key `ytv`); the microVM itself
  is still named `djbclark-ytv`. The console enforces global subdomain
  uniqueness across all Hyades users — a claim fails if anyone holds the name,
  so `ytv` being accepted proves it was free and is now reserved.
- `hyades restart` does **not** re-pull the image tag; after `./build.sh`,
  run `hyades update djbclark-ytv` (a plain restart served the stale image
  during the rename). Edge change (setconf ports key) alone is not enough
  either — cookie/sub_filter hostnames are baked into the image.
- **Why no custom port** (djbclark's decision, 2026-11-14): Hyades has two
  port systems. The shared pool is `exposeports` only — raw TCP on the host,
  reserved under `/srv/ports`, fails if another user holds it (verified:
  `get`'s old 14719 went closed when that VM was deleted). This site uses
  the other system: the Caddy edge on 443 routing by subdomain, where the
  unique, collision-checked identifier is the subdomain itself. HTTPS on a
  custom `*.sipb.cloud` port is not mintable by users (certs live with the
  edge), and plain-HTTP `exposeports` would break `__Secure-*` cookies.
  All `*.sipb.cloud` names resolve to one host IP (18.4.60.84); only 80/443
  answer there.

Config syntax can be checked without Hyades:

```bash
gtar -c etc | env -u HTTPS_PROXY -u https_proxy podman --connection hyades-podman \
  run --rm -i docker.io/library/nginx:alpine \
  sh -c 'mkdir -p /tmp/c && tar x -C /tmp/c && nginx -t -c /tmp/c/etc/nginx/nginx.conf'
```

## Use on the Echo Show 8

Open Silk → `https://ytv.sipb.cloud/tv` → Silk menu → Add bookmark.
Leave Silk's "desktop mode" off; the proxy supplies the TV UA itself.

## Known unknowns

- Whether Silk on Fire OS ships Widevine/EME: DRM'd streams may refuse to play
  even though the UI works. Non-DRM formats unaffected.
- Whether googlevideo stream URLs are IP-bound to the proxy's egress IP
  (API via Hyades in Cambridge, video fetch from home IP). If playback 403s,
  that is the likely cause.
- Lounge TV-code pairing UX if the on-screen activation copy gets affected
  by future filter changes.
