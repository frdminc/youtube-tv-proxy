#!/usr/bin/env bash
# Build the VM-free image on this Mac: python:3.12-alpine + our proxy app +
# a static Caddy (HTTP/2 front proxy), pushed to forgejo.mit.edu. Hyades runs
# it as microVM djbclark-ytv (exposed port 33733 -> https://ytv.sipb.cloud:33733).
#
#   Caddy (TLS + h2, :33733) -> proxy.py (plain HTTP, 127.0.0.1:33734)
#
# Gate secrets (gitignored) are created when absent by gate_init.py:
#   ./build.sh                 keep existing password + cookie secret
#   GATE_ROTATE=1 ./build.sh   new password and cookie secret (see README)
set -euo pipefail
export PATH="/opt/homebrew/bin:$PATH"
cd "$(dirname "$0")"

# Password -> .gate_password (0600), sha256 -> app/gate_hash.txt, random
# cookie secret -> app/gate_secret.txt. Nothing is printed.
if [ "${GATE_ROTATE:-0}" = 1 ]; then python3 gate_init.py --rotate; else python3 gate_init.py; fi

# Self-signed TLS cert (gitignored; regenerated only if absent: the Show has
# a stored exception for this exact certificate, so never replace it casually).
if [ ! -f app/cert.pem ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
    -keyout app/key.pem -out app/cert.pem \
    -subj "/CN=ytv.sipb.cloud" \
    -addext "subjectAltName=DNS:ytv.sipb.cloud,DNS:*.sipb.cloud,IP:18.4.60.84" \
    >/dev/null 2>&1
  echo "generated self-signed cert for ytv.sipb.cloud"
fi

HYADES_SCRIPTS="${HYADES_SCRIPTS:-$HOME/.agents/skills/hyades-docker/scripts}"
IMG=forgejo.mit.edu/djbclark/youtube-tv-proxy

# Caddy: the official image's static linux/amd64 binary (CGO off), pinned by
# the multi-arch index digest of caddy:2.11.9. Public pull, no login. It goes
# into /usr/local/bin in its own staging dir, never into app/.
CADDY_REF="docker.io/library/caddy@sha256:4851e54a46b206517c574821bb5cc67f170d2156041e9fbc4c9193b45e84a75b"
CADDY_SHA256="a563843e11cbce39c557bd429ebb787d56f49d51d9bbb3292cd9b36b37a60cdf"
rm -rf build && mkdir -p build/usr/local/bin
(
  unset HTTPS_PROXY https_proxy HTTP_PROXY http_proxy ALL_PROXY all_proxy
  crane export --platform linux/amd64 "$CADDY_REF" build/caddy-image.tar
)
tar -xOf build/caddy-image.tar usr/bin/caddy > build/usr/local/bin/caddy
rm -f build/caddy-image.tar
chmod 755 build/usr/local/bin/caddy
echo "$CADDY_SHA256  build/usr/local/bin/caddy" | shasum -a 256 -c -

rm -f layer.tar
gtar --owner=0 --group=0 --numeric-owner -cf layer.tar app -C build usr

HYADES_ENGINE=crane "$HYADES_SCRIPTS/hyades-registry" append --platform linux/amd64 \
  -b docker.io/library/python:3.12-alpine \
  -f layer.tar \
  -t "$IMG:app"

# crane mutate takes CSV lists. The base image's CMD ["python3"] cannot be
# cleared, so replace it with a harmless word that start.sh ignores.
HYADES_ENGINE=crane "$HYADES_SCRIPTS/hyades-registry" mutate "$IMG:app" \
  --entrypoint "/bin/sh,/app/start.sh" \
  --cmd "run" \
  -t "$IMG:latest"

rm -rf layer.tar build
echo "pushed $IMG:latest (Caddy h2 front proxy + python stdlib proxy; media relay via /gv/)"
echo "apply on Hyades: scripts/hyades update djbclark-ytv"
