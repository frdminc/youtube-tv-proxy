#!/usr/bin/env bash
# Build the VM-free OCI image (macOS or Linux CI): python:3.12-alpine + our
# proxy app + a static Caddy (HTTP/2 front proxy), pushed to a registry
# (default ghcr.io/frdminc/youtube-tv-proxy) or written to a local Docker/OCI
# tarball when YTV_OUTPUT_TAR is set.
#
#   Caddy (TLS + h2, :33733) -> proxy.py (plain HTTP, 127.0.0.1:33734)
#
# Gate secrets and TLS cert (gitignored):
#   ./build.sh                            bake local secrets/cert (created if absent)
#   GATE_ROTATE=1 ./build.sh              rotate password + cookie secret first
#   YTV_BAKE_SECRETS=0 ./build.sh         omit secrets/cert from image layers (public GHCR)
#   YTV_OUTPUT_TAR=image.tar ./build.sh   write local tarball instead of pushing
set -euo pipefail
export PATH="/opt/homebrew/bin:$PATH"
cd "$(dirname "$0")"

YTV_BAKE_SECRETS="${YTV_BAKE_SECRETS:-1}"
YTV_HOST="${YTV_HOST:-ytv.sipb.cloud:33733}"
CERT_HOST="${YTV_HOST%%:*}"

if [ "$YTV_BAKE_SECRETS" = 1 ]; then
  # Password -> .gate_password (0600), sha256 -> app/gate_hash.txt, random
  # cookie secret -> app/gate_secret.txt. Nothing secret is printed.
  if [ "${GATE_ROTATE:-0}" = 1 ]; then
    python3 gate_init.py --rotate
  else
    python3 gate_init.py
  fi

  # Self-signed TLS cert (gitignored; regenerated only if absent: the Show has
  # a stored exception for this exact certificate, so never replace it casually).
  if [ ! -f app/cert.pem ] || [ ! -f app/key.pem ]; then
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
      -keyout app/key.pem -out app/cert.pem \
      -subj "/CN=$CERT_HOST" \
      -addext "subjectAltName=DNS:$CERT_HOST${YTV_CERT_IP:+,IP:$YTV_CERT_IP}" \
      >/dev/null 2>&1
    chmod 600 app/key.pem
    echo "generated self-signed cert for $CERT_HOST"
  fi
fi

HYADES_SCRIPTS="${HYADES_SCRIPTS:-$HOME/.agents/skills/hyades-docker/scripts}"
IMG="${YTV_IMAGE:-ghcr.io/frdminc/youtube-tv-proxy}"
YTV_VM="${YTV_VM:-djbclark-ytv}"
YTV_TAG="${YTV_TAG:-latest}"

# Registry tool: use plain crane for local tarball output or non-Forgejo
# registries unless HYADES_USE_WRAPPER=1 is explicitly requested.
if [ -z "${YTV_OUTPUT_TAR:-}" ] && [ "${HYADES_USE_WRAPPER:-0}" = 1 ] && [ -x "$HYADES_SCRIPTS/hyades-registry" ]; then
  reg() { HYADES_ENGINE=crane "$HYADES_SCRIPTS/hyades-registry" "$@"; }
else
  reg() { crane "$@"; }
fi

if command -v gtar >/dev/null 2>&1; then
  TAR_BIN="gtar"
else
  TAR_BIN="tar"
fi

verify_sha256() {
  local expected="$1" file="$2"
  if command -v sha256sum >/dev/null 2>&1; then
    printf '%s  %s\n' "$expected" "$file" | sha256sum -c -
  else
    printf '%s  %s\n' "$expected" "$file" | shasum -a 256 -c -
  fi
}

# Caddy: the official image's static linux/amd64 binary (CGO off), pinned by
# the multi-arch index digest of caddy:2.11.9. Public pull, no login. It goes
# into /usr/local/bin in its own staging dir, never into app/.
CADDY_REF="docker.io/library/caddy@sha256:4851e54a46b206517c574821bb5cc67f170d2156041e9fbc4c9193b45e84a75b"
CADDY_SHA256="a563843e11cbce39c557bd429ebb787d56f49d51d9bbb3292cd9b36b37a60cdf"
rm -rf build && mkdir -p build/usr/local/bin build/stage/app
(
  unset HTTPS_PROXY https_proxy HTTP_PROXY http_proxy ALL_PROXY all_proxy
  crane export --platform linux/amd64 "$CADDY_REF" build/caddy-image.tar
)
tar -xOf build/caddy-image.tar usr/bin/caddy > build/usr/local/bin/caddy
rm -f build/caddy-image.tar
chmod 755 build/usr/local/bin/caddy
verify_sha256 "$CADDY_SHA256" build/usr/local/bin/caddy

# Stage app files cleanly so __pycache__ never enters the image, and
# YTV_BAKE_SECRETS=0 guarantees zero secret/key files can enter public layers.
cp -p app/Caddyfile app/gate.html app/proxy.py app/shim.js app/start.sh build/stage/app/
chmod 755 build/stage/app/start.sh build/stage/app/proxy.py
if [ "$YTV_BAKE_SECRETS" = 1 ]; then
  cp -p app/gate_hash.txt app/gate_secret.txt app/cert.pem app/key.pem build/stage/app/
  chmod 600 build/stage/app/gate_hash.txt build/stage/app/gate_secret.txt build/stage/app/key.pem
fi

rm -f layer.tar
cp -Rp build/usr build/stage/usr
"$TAR_BIN" --owner=0 --group=0 --numeric-owner -cf layer.tar -C build/stage app usr

BASE_IMAGE="docker.io/library/python:3.12-alpine"

if [ -n "${YTV_OUTPUT_TAR:-}" ]; then
  mkdir -p "$(dirname "$YTV_OUTPUT_TAR")"
  crane mutate --platform linux/amd64 "$BASE_IMAGE" \
    --append layer.tar \
    --entrypoint "/bin/sh,/app/start.sh" \
    --cmd "run" \
    -t "$IMG:$YTV_TAG" \
    -o "$YTV_OUTPUT_TAR"
  rm -rf layer.tar build
  echo "wrote $YTV_OUTPUT_TAR ($IMG:$YTV_TAG, bake_secrets=$YTV_BAKE_SECRETS)"
else
  reg mutate --platform linux/amd64 "$BASE_IMAGE" \
    --append layer.tar \
    --entrypoint "/bin/sh,/app/start.sh" \
    --cmd "run" \
    -t "$IMG:$YTV_TAG"

  rm -rf layer.tar build
  echo "pushed $IMG:$YTV_TAG (Caddy h2 front proxy + python stdlib proxy; bake_secrets=$YTV_BAKE_SECRETS)"
  echo "apply on Hyades: hyades update $YTV_VM"
fi
