---
schema_version: 1
handoff_id: 130c
parent_handoff_ids: [793e]
lineage: deterministic
chain: [standalone-793e]
repo: youtube-tv-proxy
workspace: main
branch: master
head_sha: 43b353e7934da82fc9a1303021137b4923d4fa25
created_at: 2026-11-21T12:35:00-05:00
writer: claude-code
---
# Handoff — YTV on the Echo Show 8: fonts fixed, blank first cast open

Parent: [[HANDOFF_standalone-793e_ytv-playback-wall_2026-11-21_793e]] (this session, Claude Code id 264ce667-fc0c-4a70-bd3b-73867418030c, continued that chain and still owns its Tier 1 log).

## The Goal
Cast YouTube from the phone to djbclark's Echo Show 8 (Silk, no ADB) through the Leanback proxy at https://ytv.sipb.cloud:33733/tv (repo ~/src/youtube-tv-proxy, forge https://forgejo.mit.edu/djbclark/youtube-tv-proxy, Hyades microVM djbclark-ytv). README subtitle (his words): "YTV: The YouTube LeanBack hack - Cast to your Echo Show (or maybe anything, try it and let me know!)". The project should become usable by other SIPB members (docs/INSTALL.md).

## Where We Are
- Playback works most of the time. Icons now render (font fix deployed, he confirmed "Icons work now").
- Open: intermittent blank screen on the first cast (about half of loads before; today his first try was blank, the 2nd and 3rd played). Tracked in issue https://forgejo.mit.edu/djbclark/youtube-tv-proxy/issues/1 (open, 0 comments).
- Repo state: master, clean, pushed, head 43b353e. Deployed image includes d15a9b5 (fonts); later commits are docs only (ee1edfb, 43b353e), so no redeploy is pending.
- The server log req.log and err.log were purged to 0 bytes at about 17:30Z on 2026-11-21 (his choice, option "purge the whole log now"). Any evidence for issue #1 must come from loads after that.
- No Google "YouTube on TV" grant was visible to him at myaccount.google.com/permissions; nothing to revoke.

## What We Tried
- Stripping `onesieHotConfig` from /tv_config to force the plain /player route: the app reads it unchecked (`TypeError ... reading 'baseUrl'`) and the player stayed blank. Removed (78e18f2). I tested it on his Show without verifying first: he got a blank screen.
- Renaming the cast name "YouTube on TV": started (JS literal + screen_name request rewrite), then he said a standard Google/YouTube name needs no change. Reverted, nothing committed or deployed. The name is the app's built-in default (`nY:"YouTube on TV"` in the kabuki base JS and `screen_name=YouTube%20on%20TV` in the pairing request).
- Let's Encrypt on ytv.sipb.cloud:33733: not workable (port 80/443 belong to the SIPB edge, DNS-01 needs sipb.cloud DNS). Research only.
- Claimed earlier that a "YouTube on TV" grant could be revoked: unverified, he saw none; docs softened (43b353e).

## Key Decisions
- Do not rewrite googlevideo URLs in /youtubei/v1/player responses; the shim reroutes at request time (82118f5). `/__mode?gv=1` or `YTV_REWRITE_PLAYER_GV=1` restores the old rewrite.
- Relay the app's gstatic fonts same-origin: the @font-face rules point at www.gstatic.com whose CORS header allows only https://www.youtube.com, so Silk refused them (DBG FONTS showed `error`). The proxy rewrites them to /gst/ytlr/fonts/<file> and fetches them itself (strict filename allowlist, in-memory cache, no client headers upstream). Commit d15a9b5.
- Leave the device name and the "YouTube on TV" Google grant label alone (his call).
- Not renaming the repo (he dropped it); only the README subtitle was added.

## Decisions
- [decision] Relay gstatic fonts via /gst/ on our origin; rejected: whitelisting CORS or editing CSS client-side; because the CORS header allows only www.youtube.com and the proxy already rewrites the stylesheet. Commit d15a9b5.
- [decision] Keep googlevideo URLs untouched in /player responses; rejected: the old rewrite; because the shim handles them at request time and one plain-route load played with them untouched.
- [decision] Never strip onesieHotConfig; rejected: stripping it to force the plain route; because the app throws and the player stays blank.
- [ruling] "Icons work now." (djbclark, 2026-11-21)
- [ruling] "Oh if that is just a standard Google/YouTube name ww don't need to try to change it!" (djbclark, 2026-11-21)
- [ruling] "Just change the README.md to have a subtitle" (djbclark, 2026-11-21)
- [ruling] "Yes, build it. II3 Open an issue for this and include the clue. I'll see if it happens again or not. Also in issue mention clock times are useful." (djbclark, 2026-11-21)
- decided_in [[HANDOFF_standalone-793e_ytv-fonts-blank-cast_2026-11-21_130c]]

## Relations
- continues [[HANDOFF_standalone-793e_ytv-playback-wall_2026-11-21_793e]]

## Evidence & Data
- Fonts: on the Show `YouTube Icons Outlined` and `YTSans` were `error` in DBG FONTS while Roboto was `loaded`; after deploy the proxied stylesheet has no www.gstatic.com font URLs and /gst/... returns 200 font/ttf 51852 bytes.
- Casts since 16:00Z on 2026-11-21: only two reached the media step (16:05:48 and 16:26:59), both on the Onesie route (POST <googlevideo>/initplayback 200) and played. The blank try left no media request.
- Clue, not confirmed: at 15:43:55Z a load's direct Onesie request to a *.c.youtube.com/initplayback host failed (DBG RES st 0), then the plain /youtubei/v1/player route (DBG PROBE play OK, ustreamer true) played (MSE codecs added, canplay/playing at 15:43:58). One sample for the plain route, not a rate.
- /tv_config always carries onesieHotConfig (len about 52k), so the route choice is client side or YouTube side.
- Tests: python3 -B -m unittest discover -s tests, 22 pass at d15a9b5 (17 before it; the 5 font tests are new). Build: bgrun ./build.sh then hyades update djbclark-ytv (see Quick Start); /healthz ok after deploy and after the log purge.
- Files: app/proxy.py (fetch_font, rewrite_fonts, FONT_PATH_RE, /gst/ route), tests/test_proxy.py (FontRelayTest), README.md, docs/INSTALL.md.
- Scratchpad (session-local, may vanish): /private/tmp/claude-502/-Users-djbclark-src/264ce667-fc0c-4a70-bd3b-73867418030c/scratchpad/ (base.js, main.css, screenshots). Log excerpts and the cookie jar were deleted.

## Operator Feedback
- Wants clock times of failing casts in issue #1; will watch for the blank screen himself.
- Does not want agents to touch Google/YouTube-standard names.
- Authorized builds despite the load gate once; for later builds use bgrun first (it held more than 10 min once, he then authorized a direct `bash build.sh`).

## Where We're Going
1. Wait for his next report of a blank first cast (ask for the clock time of each try and whether /tv was freshly reloaded), then read the log for that window: `TVCFG`, `PLAYER ... keep_gv=... ctx=...`, `DBG PROBE`, `DBG PLAYERDBG`, `DBG JS-ERR/REJECT/CONSOLE`, `DBG FONTS`, `DBG RES ... initplayback`, and add the finding to issue #1 (comment).
2. Optional, needs his yes: trial the trusted-certificate route via Hyades `ports` (https://ytv.sipb.cloud/ on 443 with the platform certificate, no :33733): in-VM Caddy listens on plain HTTP (for example 8080), `ports: {"ytv": 8080}`, drop `exposeports`, `YTV_HOST=ytv.sipb.cloud`. Unverified: whether the shared SIPB edge streams the initplayback POST and WebSockets, its timeouts, user-agent blocks. The Show would need to sign in and pair again on the new origin. Run the trial beside the current deployment, not instead of it.
3. Not done: docs/INSTALL.md untested on a fresh host; build.sh with plain crane unrun; the zcode TUI repaint-duplication bug not reported upstream (search issues first, item 43); check whether `gpt-6.2-astra` exists vs `gpt-6-astra`.
4. Other agents: djbclark-ade lead is Paseo agent b537b591-661f-4a17-b14a-5f5526b18a5a (took over from 1379c0b9; acked 2026-11-21). Routing/aiuse follow-ups (aiuse feature for dated changes, Carbon-aware routing) were handed to the herdr tab aiuse-src (Claude session aiuse-79, cwd ~/src/aiuse); do not do that work here and do not edit djbclark-ade code.

## Detached jobs
none

## Quick Start
```bash
H=~/.agents/skills/hyades-docker/scripts/hyades
# read a window of the log (no --help on live-service CLIs)
$H tmprun 'grep -a " TVCFG\| PLAYER /youtubei/v1/player?\| DBG PROBE\| DBG PLAYERDBG\| DBG FONTS\| DBG JS-ERR\| DBG REJECT\| DBG RES.*initplayback\|GV .*initplayback" /mnt/ytv_logs/req.log | tail -60'
python3 -B -m unittest discover -s ~/src/youtube-tv-proxy/tests   # 22 tests
# build and deploy (bgrun first; override only with his OK)
cd ~/src/youtube-tv-proxy && ~/ops/site-private-djbclark/bin/bgrun ./build.sh && $H update djbclark-ytv
# issue 1 comment: ~/.claude/skills/forgejo/scripts/forgejo-api POST /repos/djbclark/youtube-tv-proxy/issues/1/comments --data @body.json --yes
```
Gate login: user `ytv`, password in ~/src/youtube-tv-proxy/.gate_password (not copied here).
