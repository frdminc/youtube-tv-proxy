# youtube-tv-proxy

Reverse proxy that makes YouTube's Leanback TV web app (`youtube.com/tv`)
usable from any browser — built for the Echo Show 8 (3rd gen), whose Fire OS
has ADB/sideload patched out, via its Silk browser.

**URL (djbclark's choice, 2026-11-14): `http://ytv.sipb.cloud:33733/tv`** —
Hyades exposed port (raw TCP on the shared host, reserved under `/srv/ports`),
nginx listening on 33733. The former Caddy-edge route (`https://…` on 443)
was removed at his direction; only the port serves. Plain HTTP by necessity:
users cannot mint TLS certs for `*.sipb.cloud` (the edge owns them, and it
listens on 443 only) — so on this URL prefer **guest mode**; `Secure`-flagged
sign-in cookies are dropped by browsers on insecure origins.

## Status (2026-11-14)

- TV UA rewrite confirmed server-side (TV-specific cookies served through a
  desktop-UA client; `www.youtube.com` fully rewritten to
  `ytv.sipb.cloud:33733` in bodies, zero stale refs).
- Leanback SPA boots, renders, and issues real Lounge pairing codes via
  `yt.be/activate` (left un-rewritten on purpose). **Guest mode validated on
  the port origin** — signed-out recommendation grid loads.
- Port 33733: free per console reservation (the authoritative check — it
  fails if another user holds it), TCP-reachable off-campus (verified from
  vps-primary, egress 2.28.231.104). Note: Titan-2 `/dev/tcp` probes are
  unreliable evidence — they fail on known-open 443 too.
- Allowlist (both ranges below) is spoof-proof on the raw port as well:
  with no edge in front, client-supplied `X-Forwarded-For` is only honored
  from trusted private-range proxies, so `allow/deny` sees the true address
  (forged in-range / chained headers verified ignored in `/echo`).
- `nginx -t` clean via the remote podman host; startup log warning-free.

Allowed ranges: `18.0.0.0/11` (MIT campus — djbclark's Mac egresses via a
MITnet tailscale exit node; whois of 18.25.134.227) and `74.96.0.0/12`
(Verizon Business VIS-BLOCK — the home Wi-Fi ISP the Echo Show 8 egresses
from; whois of 74.104.165.178). Widen if an egress IP rotates out.

## Security

- **No Google-account exposure**: the proxy is a dumb pipe. Pairing is
  phone ↔ Google directly; credentials never transit the proxy, and the
  lounge token is YouTube-scoped. Session cookies live in the client
  browser; nginx access logs record the request line only. A stranger
  admitted by the IP filter gets their own guest session.
- Basic auth deliberately omitted (djbclark: "IP address ranges would be
  enough"); trivial to add (`auth_basic`) if freeloading ever matters.
- Hyades marks `exposeports` dangerous (public internet, shared namespace).
  This one is deliberate, user-ordered, and still IP-allowlisted inside
  nginx.

## Build and deploy

```bash
./build.sh                                        # crane-append layer, push to forgejo.mit.edu
~/src/sipb-agent-skills/skills/hyades-docker/scripts/hyades update djbclark-ytv
```

Commits publish via `git-forgejo -C ~/src/youtube-tv-proxy push origin master`
(`git-commit-own` commits but its plain `git push` cannot authenticate by design).

Config (`hyades getconf djbclark-ytv`): image `forgejo.mit.edu/djbclark/youtube-tv-proxy`,
`ports: {}` (no subdomain route), `exposeports: [33733]`.

Gotchas learned 2026-11-14:

- `hyades restart` does **not** re-pull the image tag; after `./build.sh`,
  run `hyades update djbclark-ytv`.
- The exposed port's connection reaches nginx on a console-remapped internal
  port (`$server_port` reports 1234 in `/echo`), so never bake `$server_port`
  into rewrites — the public origin `http://ytv.sipb.cloud:33733` is
  hardcoded in `sub_filter`/`proxy_redirect`.
- Account 10-microVM quota: `get` (+ volumes) was retired to make room;
  `jevlike` untouched.
- `~/.ssh/known_hosts` once carried a leaked banner line that broke Go-SSH
  (`podman --connection hyades-podman`); fixed 2026-11-14.
