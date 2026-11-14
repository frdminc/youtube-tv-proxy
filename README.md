# youtube-tv-proxy

Reverse proxy that makes YouTube's Leanback TV web app (`youtube.com/tv`)
usable from any browser — built for the Echo Show 8 (3rd gen), whose Fire OS
has ADB/sideload patched out, via its Silk browser.

Deployed on Hyades as microVM `djbclark-ytv`:
`https://djbclark-ytv.sipb.cloud` → container port 8080 → `https://www.youtube.com`.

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

## Build and deploy

```bash
./build.sh                                        # crane-append layer, push to forgejo.mit.edu
~/src/sipb-agent-skills/skills/hyades-docker/scripts/hyades update djbclark-ytv
```

First-time creation was:
`hyades create djbclark-ytv forgejo.mit.edu/djbclark/youtube-tv-proxy 8080 && hyades start djbclark-ytv`.

Config syntax can be checked without Hyades:

```bash
gtar -c etc | env -u HTTPS_PROXY -u https_proxy podman --connection hyades-podman \
  run --rm -i docker.io/library/nginx:alpine \
  sh -c 'mkdir -p /tmp/c && tar x -C /tmp/c && nginx -t -c /tmp/c/etc/nginx/nginx.conf'
```

## Use on the Echo Show 8

Open Silk → `https://djbclark-ytv.sipb.cloud/tv` → Silk menu → Add bookmark.
Leave Silk's "desktop mode" off; the proxy supplies the TV UA itself.

## Known unknowns

- Whether Silk on Fire OS ships Widevine/EME: DRM'd streams may refuse to play
  even though the UI works. Non-DRM formats unaffected.
- Whether googlevideo stream URLs are IP-bound to the proxy's egress IP
  (API via Hyades in Cambridge, video fetch from home IP). If playback 403s,
  that is the likely cause.
- Lounge TV-code pairing UX if the on-screen activation copy gets affected
  by future filter changes.
