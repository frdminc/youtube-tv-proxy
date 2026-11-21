---
schema_version: 1
handoff_id: 793e
parent_handoff_ids: []
lineage: none
chain: [standalone-793e]
repo: youtube-tv-proxy
workspace: main
branch: master
head_sha: f365a6d66708b92cbb03fe3532d5d3895faab508
created_at: 2026-11-21T04:57:00-05:00
writer: claude-code
---
# Handoff — Echo Show 8 YouTube TV proxy: playback wall

Lineage: none. The previous agent was a zcode (GLM-5.3) session in herdr tab `echo-show-8` (pane w3H:p12, session sess_a79c3ecb-3839-41bb-ad27-4fa580f1680c). Its own `/handoff` turn failed ("Turn execution failed"), so this document was written by a Claude Code session in herdr tab "10" (w3H:t1K) from the tab's scrollback, the repo and zcode's project memory. No other handoff chain for this repo was found (no `docs/handoffs/` existed).

## The Goal
Use YouTube on djbclark's Echo Show 8 (3rd gen "rhodes", Fire OS 7.5.7.x; ADB/sideload impossible) through its Silk browser via a Leanback proxy, `https://ytv.sipb.cloud:33733/tv`. Primary goal (clarified 2026-11-16): cast from the phone ("Add a device" + TV code) and play video on the Show.

## Where We Are
- Proxy: Python stdlib `app/proxy.py` on Hyades microVM `djbclark-ytv`, exposed port 33733, self-signed TLS (Silk accepts it). Healthz probed 2026-11-21: 200 in 0.2 s. Last request in req.log is 2026-11-16 ~15:00 UTC; the Show has not been tested since.
- WORKING: browse/search, sign-in (root cause was the Authorization header being stripped, fixed in `8fc3d52`), lounge TV-code pairing (phone sees the Show; WS tunnel + shim covers `googlevideo.com`, `c9ccf03`).
- OPEN (only wall): playback fails instantly with "Something went wrong", even on non-DRM videos. Diagnostics are live (`239a5ad`): `/youtubei/v1/player` responses are logged as `PLAYER … status= reason= streamingData_keys= formats=`. No PLAYER verdict line has been read yet because he has not completed a cast/play attempt since `239a5ad`.
- Suspect: per-session `<UUID>-panelresearch.googlevideo.com/eligibility_check` probes fail in the `/gv/` relay (`Name does not resolve`, retried every few seconds). Unproven whether they gate playback.
- Git: master at f365a6d66708b92cbb03fe3532d5d3895faab508 (local commits ahead of origin: the zcode session's pushes failed with "could not read Username for forgejo.mit.edu"; use `git-forgejo`). Dirty tree not ours: `heist_watch.py` modified, `app/__pycache__/proxy.cpython-314.pyc` modified (tracked pyc: should be untracked/ignored).
- Tests run this session: none. Probes only (healthz curl, req.log grep).

## What We Tried
1. nginx UA-rewrite proxy: sign-in died on OAuth device-flow 400s; the 400→pending mask plus a "token heist" (exchange the approved code from the Mac, plant at `/mnt/ytv_tokens/response.json`) got the Show signed in. Playback was dead because signed media URLs are IP-bound to Hyades and SABR/UMP needs a server-side relay.
2. Replaced nginx with the Python proxy (`/gv/` media relay, `shim.js`). Sign-in then regressed: the hand-rolled allowlist dropped `Authorization`; fixed in `8fc3d52`. A bare-host googlevideo regex rewrite corrupted API JSON (reverted); forwarding upstream `Connection: close` made the browser churn TCP (fixed by stripping hop-by-hop headers).
3. Lounge pairing failed because the lounge WebSocket runs on `web-channel-*.googlevideo.com`, which the shim did not tunnel; fixed in `c9ccf03`. He then chose self-signed HTTPS on 33733 as an experiment (`0f6a451`); Silk accepted the cert and pairing worked. Whether TLS was strictly required for pairing was never isolated.
4. Wrong turns worth not repeating: truncated copy-pasted device codes gave misleading results three times; extracting a code from a log once overwrote a still-valid token file with an 80-byte pending response (always `jq`-check before `cp`); minting with extra scopes returns `restricted_client` (use only the `flexible-api` scope).

## Key Decisions
Chosen: Hyades-hosted Python proxy with media relay ("MIT has near unlimited bandwidth", his B1 call); port 33733 only, no 443 route; self-signed TLS accepted on the Show. Rejected: proxy-held Google session (datacenter-IP login risks flagging his account); cookie injection (no ADB); nginx (cannot rewrite varying googlevideo hostnames).

## Decisions
- [decision] Python stdlib proxy with /gv/ relay; rejected: nginx sub_filter; because googlevideo hosts vary per request and sub_filter is literal-only. decided_in [[HANDOFF_standalone-793e_ytv-playback-wall_2026-11-21_793e]]
- [decision] Self-signed TLS on 33733; rejected: plain HTTP; because he chose to try it and Silk accepts the warning (pairing worked afterwards). decided_in [[HANDOFF_standalone-793e_ytv-playback-wall_2026-11-21_793e]]
- [ruling] "we can use https, we just can't use it on 443" (djbclark, 2026-11-16)
- [ruling] "MIT has near unlimited bandwidth" (djbclark, 2026-11-15)

## Relations
- decided_in [[HANDOFF_standalone-793e_ytv-playback-wall_2026-11-21_793e]]

## Evidence & Data
- Repo: ~/src/youtube-tv-proxy (forge: forgejo.mit.edu/djbclark/youtube-tv-proxy); README documents architecture, sign-in/heist procedure and the DNS-wedge gotcha. Gate login is in the README and zcode memory: not copied here.
- zcode project memory (long, authoritative narrative): ~/.zcode/cli/memories/projects/src-91eaf2a7d33bdb8f/memory/project-youtube-tv-proxy-echo-show.md and project-echo-show-8-smarttube-sideload.md.
- Logs: `hyades tmprun 'grep -a PLAYER /mnt/ytv_logs/req.log | tail'` (hyades = ~/.agents/skills/hyades-docker/scripts/hyades; the grep needs -a).
- Ops gotcha: after `hyades update djbclark-ytv`, if healthz is instant but /tv hangs 30 s+, run `hyades restart djbclark-ytv` once more (pasta DNS wedge).
- Token session lifetime: access ~17 h; if sign-in lapses, repeat mint/approve/exchange/plant (`heist_watch.py`), delete `response.json` after delivery.

## Operator Feedback
He saw the zcode TUI repaint-duplication in both Ghostty and Cursor (zcode 0.17.1 renderer bug, not a terminal bug; not reported upstream yet). He is the only one who can operate the Show: every verdict needs his cast/play attempt.

## Where We're Going
1. Ask djbclark to reload `https://ytv.sipb.cloud:33733/tv` on the Show (re-sign-in via QR only if Silk lost the session) and cast/play one video; then read the verdict: `hyades tmprun 'grep -a "PLAYER" /mnt/ytv_logs/req.log | tail -20'`.
2. Branch on it: `UNPLAYABLE`/no streamingData means an integrity/context wall (heavy paths: server-side SABR handshake à la Kira, or PO-token/BotGuard); streamingData present but no `/gv/` media requests means fix the SABR config delivery or shim; `/gv/` UMP requests that fail means harden the relay (streaming POSTs, long responses). Also fix the `panelresearch` eligibility_check relay failure (answer it locally or ignore the host) and see whether it changes anything.
3. Housekeeping: publish the repo with `git-forgejo -C ~/src/youtube-tv-proxy push origin master`; untrack the tracked `app/__pycache__/*.pyc`; commit or discard `heist_watch.py` (ask: it is the zcode session's edit); optional upstream report of the zcode renderer duplication.

## Detached jobs
none (this session started none; zcode's armed background captures from 2026-11-16 have expired).

## Quick Start
```bash
git -C ~/src/youtube-tv-proxy status -sb; git -C ~/src/youtube-tv-proxy log --oneline -5
curl -sk -m 15 -o /dev/null -w '%{http_code} %{time_total}s\n' https://ytv.sipb.cloud:33733/healthz
H=~/.agents/skills/hyades-docker/scripts/hyades; $H tmprun 'grep -a PLAYER /mnt/ytv_logs/req.log | tail -20'
```

## Update 2026-11-21 (same day, later): fixes shipped, playback proven headless

State after this update (supersedes "Where We Are"/"Where We're Going" above where they conflict; head is the commit named below):
- Root causes found by a Fable 5.2 read-only review plus a headless Chromium test: (1) proxy.py rewrote media/youtube URLs to `http://` while serving https (mixed content), fixed in c470b4d; (2) after that, the player got status OK + SABR config but Chromium refused the streaming-body POST `/gv/<host>/initplayback` over HTTP/1.1 (net::ERR_ALPN_NEGOTIATION_FAILED); fixed by putting Caddy in front for HTTP/2 (e310b10). The eligibility_check suspect is refuted (UUID-prefixed names do not exist in DNS; harmless).
- Also shipped in e310b10: /gv/ and /ws/ host allowlists, Cookie (minus gate cookie) and Bearer-only Authorization forwarded, single Content-Type/Server headers, AUTH log truncation + token redaction, gate password rotated (random, in gitignored `.gate_password`; cookie = HMAC of a secret; old literal remains in git history and in heist_watch.py's dirty copy), README rewritten, tracked pyc untracked, tests in tests/.
- Deployed live (image sha256:05d1a000..., `hyades update djbclark-ytv`): ALPN h2 verified, /tv 200 with the new cookie, old cookie 302.
- Local proof: headless Chrome through Caddy + proxy.py played video (currentTime 23 s then 43 s). NOT yet tested on the Show.
- Known limits: start.sh and the amd64 Caddy binary were only checked indirectly (it deployed and h2 answers, so they run); the real client IP behind Caddy shows as X-Forwarded-For (verify in req.log); heist_watch.py is obsolete and broken by the rotation (do not run it).

Next action: djbclark reads the new gate password (`cat ~/src/youtube-tv-proxy/.gate_password`; at operator request it is now a short lowercase word, set after e310b10 by writing the file and re-running build.sh, which keeps the cookie secret), re-passes /gate on the Show at https://ytv.sipb.cloud:33733/gate (Silk's cert exception should persist: same cert), reloads /tv, casts one video. Then read: `$H tmprun 'grep -a " PLAYER \| GV .*videoplayback" /mnt/ytv_logs/req.log | tail -20'`. If it plays: finish (consider revoking the "YouTube on TV" grant and clearing old req.log bodies). If not: check whether the Show emits POST /gv/.../initplayback at all, then investigate Silk-specific behavior. Housekeeping left: heist_watch.py (zcode's dirty edit) should be deleted or fixed with the owner's OK.

## Update 2026-11-21 (later): PLAYBACK WORKS ON THE SHOW

djbclark confirmed video plays on the Echo Show 8 after casting from the phone (gate password now the short `.gate_password`, commit 8b9c775). The log shows `/gv/` `initplayback` and repeated `videoplayback` requests returning 200 from the Show's IP, with fmt=399 (AV1 video) and afmt=251 (Opus). The first attempt after the h2 deploy failed with no `/gv/` requests at all (the player got status OK and stopped); a second attempt after d1375aa (debug beacon `/__dbg` in shim.js, full QOE logging) succeeded, so the first failure was likely a stale page/shim cached in Silk or a one-off, not isolated. If it recurs: read `DBG`/`QOE` lines in req.log.

Remaining housekeeping: revoke the "YouTube on TV" grant (Google account security page) and purge old `req.log` bodies that hold earlier OAuth tokens; delete or fix obsolete heist_watch.py (zcode's dirty edit, owner's OK needed); decide whether to keep the debug beacon (small, gated by the cookie).

## Update 2026-11-21 (evening): intermittent playback, working hypothesis

Playback worked on the Show on 12:38 and 13:12 UTC and failed at 12:24, 12:56 (after d1375aa) with identical symptoms: `/youtubei/v1/player` status OK + SABR config, then NO `/gv/` request at all, the player sits buffering ~10 s (QOE `vps=…B…`), then errors (`ER`); no JS error, no `<video>` error. In the successful 13:12 run the shim's RES trace shows the page calling Google DIRECTLY (not via the proxy) for the attestation flow: `www.google.com/js/th/…` (BotGuard script) and `jnn-pa.googleapis.com/$rpc/google.internal.waa.v1.Waa/GenerateIT` (xmlhttprequest, 200), then the `/gv/` `videoplayback` fetches. Hypothesis: the player waits for that BotGuard/WAA integrity token; when the attestation step fails or stalls in Silk, it never starts fetching and errors after ~10 s. Not proven: no failing run has been traced since the RES trace shipped (f5288cf, image 731de5ad). Next failure: read `DBG RES` lines for `jnn-pa.googleapis.com` / `www.google.com/js/th` (st=0 or missing = failed/blocked) and `DBG JS-ERR|REJECT|CONSOLE-*`.

## Correction 2026-11-21 (late): the attestation hypothesis above is probably wrong

An independent code analysis of the player found every successful load took the Onesie route (an encrypted POST to `<googlevideo host>/initplayback`) and every failure took the plain `/youtubei/v1/player` route, which never produced a media request. Attestation runs at page load on both routes (a correlate, not the gate). Stripping `onesieHotConfig` from `/tv_config` was tried to force the plain route and BREAKS the app (`TypeError ... reading 'baseUrl'`, blank player), so that switch was removed. Fix shipped: `googlevideo` URLs in `/player` responses are no longer rewritten (82118f5); effect on the plain route untested. Probes: `DBG PROBE`, `PLAYERDBG`, `TVCFG`, `FONT-RES`/`FONTS`. Open: icon fonts render as boxes; the red ✕ in the URL bar is the self-signed certificate; revoke the Google "YouTube on TV" grant, then purge `req.log`.
