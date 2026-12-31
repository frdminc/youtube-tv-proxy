# Installing youtube-tv-proxy on your own Hyades microVM

This makes YouTube's TV app (Leanback, `youtube.com/tv`) usable from a browser
that has no YouTube app: built for the Echo Show 8 (Fire OS, no ADB), whose
Silk browser then plays video you cast from your phone ("Add a device" + TV
code). It also works from any desktop browser. Time: about 20 minutes plus
DNS. You need a [Hyades](https://hyades.mit.edu) account (SIPB, MIT) or any
container host, and a registry you can push to (examples use `ghcr.io`).

## 0. What you get

`https://YOUR-HOST:PORT/tv`: a self-signed-TLS, password-gated proxy. Caddy
terminates TLS with HTTP/2 (Chromium refuses the player's streaming POST over
HTTP/1.1) and forwards to `app/proxy.py` (Python stdlib), which rewrites the
TV app so its API, media (`googlevideo.com`) and lounge WebSocket traffic all
go through your host. Architecture and the reasons for each piece are in
[README.md](../README.md).

## 1. Prerequisites on the build machine (macOS or Linux)

```bash
brew install crane gnu-tar    # linux: crane from go-containerregistry, GNU tar
```

Also `openssl`, `python3`, `shasum`, `bash`. No Docker, podman or local VM
is needed: the image is assembled with `crane` on top of
`python:3.12-alpine` plus a pinned static Caddy.

Log in to your registry once: `crane auth login ghcr.io -u USER` (a
token with `write:packages`). You can also build a local Docker-loadable
tarball without a registry via `YTV_OUTPUT_TAR=ytv.tar ./build.sh`, or run the
prebuilt secret-free image `ghcr.io/frdminc/youtube-tv-proxy:latest` with
runtime environment variables (`YTV_GATE_HASH_VAL` or `YTV_GATE_PASSWORD`,
`YTV_GATE_SECRET_VAL`, `YTV_TLS_CERT_PEM`, `YTV_TLS_KEY_PEM`).

## 2. Choose your names

| Setting | Default (author's) | Set it to |
|---|---|---|
| `YTV_HOST` | `ytv.sipb.cloud:33733` | the public `host:port` you will browse |
| `YTV_IMAGE` | `ghcr.io/frdminc/youtube-tv-proxy` | a path you can push to, lower case |
| `YTV_VM` | `djbclark-ytv` | your Hyades microVM name |
| `YTV_CERT_IP` | none | optional IP for the certificate's SAN |

Any `NAME.sipb.cloud` resolves (wildcard DNS) to the Hyades host, so
`YTV_HOST` can be `anything.sipb.cloud:PORT`; the author's is
`ytv.sipb.cloud:33733`. Hyades' normal `ports` mapping only serves
`https://NAME.sipb.cloud` on 443 with the platform's certificate, but this
proxy needs HTTP/2 on its own TLS listener and a non-443 port, so it uses
`exposeports` instead: the port is published on the host's public address in
a namespace shared by every Hyades user. Pick a high port nobody else uses and
use the **same** number in `YTV_HOST` and `exposeports`. That port is open to
the internet: read Hyades' rules on exposed ports first, and note that the
password gate below is the only access control on `/tv`. For your own domain
instead of `*.sipb.cloud`, ask `sipb-hyades-root@mit.edu`.

```bash
export YTV_HOST=ytv.example.org:33733 YTV_IMAGE=ghcr.io/YOU/youtube-tv-proxy YTV_VM=you-ytv
```

## 3. Build and push

```bash
git clone https://github.com/frdminc/youtube-tv-proxy.git && cd youtube-tv-proxy
python3 -B -m unittest discover -s tests   # stdlib unit tests, no network
./build.sh
```

`build.sh` creates, once, gitignored and baked into the image:

- `.gate_password`: the login password for `/gate` (random, mode 0600). To use
  a short one you can type on a TV, write it into `.gate_password` **before**
  the first build, or edit it and re-run `./build.sh` (cookies stay valid).
  `gate_init.py` derives `app/gate_hash.txt` and `app/gate_secret.txt`.
- `app/cert.pem` and `app/key.pem`: a self-signed certificate for the host
  name in `YTV_HOST`, valid one year. **Keep these files.** Silk stores your
  "accept the warning" decision per certificate; regenerating makes you accept
  again. Back them up with the password file.

It pushes `IMAGE:latest`. Nothing secret is in git; the image is private to you
only if your registry package is private (then run
`hyades login REGISTRY` once with a read-only token).

## 4. Create and start the microVM

```bash
hyades create $YTV_VM $YTV_IMAGE 8000      # the port argument is replaced in the next step
hyades getconf $YTV_VM > c.json
```

Edit `c.json` so the microVM's entry has no `ports` and these other keys (the
author's live config is the same with `envs` empty, because the defaults are
its own host name):

```json
{ "image": "ghcr.io/YOU/youtube-tv-proxy",
  "ports": {},
  "volumes": {"ytv_logs": "/var/log/nginx", "ytv_tokens": "/srv/tvtokens"},
  "envs": {"YTV_HOST": "ytv.example.org:33733"},
  "network": "",
  "exposeports": [33733] }
```

then `hyades setconf $YTV_VM "$(jq -c . c.json)"` and `hyades start $YTV_VM`.
(`ytv_logs` is where `req.log` goes; `ytv_tokens` is only a delivery hatch
for a planted `response.json`, normally empty.) Check:

```bash
curl -sk https://YOUR-HOST:PORT/healthz        # ok
```

Later pushes: `hyades update $YTV_VM` (`restart` does not re-pull). If `/tv`
hangs for 30 s+ right after an update while `/healthz` is instant, run
`hyades restart $YTV_VM` once more (DNS wedge, see README).

## 5. Use it on the device

1. In the TV's browser open `https://YOUR-HOST:PORT/gate`, accept the
   certificate warning, sign in as `ytv` with the password from
   `.gate_password` (once: a year-long cookie follows).
2. Open `/tv`. Choose **Sign in** and finish the Google device-code prompt
   on your phone, or use guest mode.
3. On the phone's YouTube app: Settings, **Watch on TV**, **Enter TV code**,
   type the code the proxy page shows, then cast a video.

## 6. If it does not work

Logs live on the `ytv_logs` volume. Read them without a shell:

```bash
hyades tmprun 'grep -a " PLAYER \| DBG \| GV " /mnt/ytv_logs/req.log | tail -30'
```

- `PLAYER … status=OK` then no `GV` lines: the browser failed before fetching
  media. The shim reports page errors, `MediaSource` codec support and failed
  `/gv/` fetches as `DBG` lines (needs the gate cookie): read those first.
- `QOE` lines carry YouTube's own playback error codes.
- `status=UNPLAYABLE`: an upstream integrity wall; try another video.
- `GV-DENIED` / `WS-DENIED`: the relay only allows `*.googlevideo.com`,
  `*.youtube.com` hosts.

## 7. Security and privacy notes

- The log holds your device's Bearer tokens and cookies for requests the proxy
  relays (AUTH bodies are truncated and redacted, but older or other logging
  may still contain secrets). Treat `ytv_logs` as secret; purge it, and when finished look for the
  sign-in grant at myaccount.google.com/permissions and revoke it if it is listed
  (on the author's account no entry appeared, so the name is not confirmed).
- The proxy relays traffic on your behalf from a datacenter IP; do not give it
  a primary Google account you cannot afford to have flagged.
- `/gv/` is not behind the gate (it only reaches Google media hosts, and the
  signed URLs are useless to others), the rest of the site is.
- Rotate the password and cookie secret: `GATE_ROTATE=1 ./build.sh` then
  `hyades update $YTV_VM`; every device must pass `/gate` again.
