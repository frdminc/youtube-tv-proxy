#!/usr/bin/env bash
# Build the VM-free image on this Mac: python:3.12-alpine + our proxy app,
# pushed to forgejo.mit.edu. Hyades runs it as microVM djbclark-ytv
# (exposed port 33733 -> http://ytv.sipb.cloud:33733).
set -euo pipefail
cd "$(dirname "$0")"

# Basic-auth hash for /gate (password lives in proxy.py; hash is gitignored).
PW=$(python3 - <<'EOF'
import re
src = open("app/proxy.py").read()
print(re.search(r'GATE_COOKIE_VALUE = "([^"]+)"', src).group(1))
EOF
)
python3 -c "import hashlib; print(hashlib.sha256(b'$PW').hexdigest())" > app/gate_hash.txt

# Self-signed TLS cert (gitignored; regenerated if absent).
if [ ! -f app/cert.pem ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
    -keyout app/key.pem -out app/cert.pem \
    -subj "/CN=ytv.sipb.cloud" \
    -addext "subjectAltName=DNS:ytv.sipb.cloud,DNS:*.sipb.cloud,IP:18.4.60.84" \
    >/dev/null 2>&1
  echo "generated self-signed cert for ytv.sipb.cloud"
fi

rm -f layer.tar
gtar --owner=0 --group=0 --numeric-owner -cf layer.tar app

HYADES_SCRIPTS="${HYADES_SCRIPTS:-$HOME/.agents/skills/hyades-docker/scripts}"
IMG=forgejo.mit.edu/djbclark/youtube-tv-proxy

HYADES_ENGINE=crane "$HYADES_SCRIPTS/hyades-registry" append --platform linux/amd64 \
  -b docker.io/library/python:3.12-alpine \
  -f layer.tar \
  -t "$IMG:app"

HYADES_ENGINE=crane "$HYADES_SCRIPTS/hyades-registry" mutate "$IMG:app" \
  --entrypoint "python3" \
  --cmd "/app/proxy.py" \
  -t "$IMG:latest"

rm -f layer.tar
echo "pushed $IMG:latest (python stdlib proxy; media relay via /gv/)"
echo "apply on Hyades: scripts/hyades update djbclark-ytv"
