#!/usr/bin/env bash
# Build the image VM-free on this Mac: append our nginx.conf as a layer onto
# nginx:alpine, push to forgejo.mit.edu. Hyades runs the result as microVM
# djbclark-ytv (https://djbclark-ytv.sipb.cloud -> container port 8080).
set -euo pipefail
cd "$(dirname "$0")"

# Basic-auth credential: generated once, kept local (gitignored), baked into
# the image. Print it here whenever a fresh one is created.
if [ ! -f etc/nginx/.htpasswd ]; then
  PW=$(openssl rand -base64 12)
  printf 'ytv:%s\n' "$(openssl passwd -apr1 "$PW")" > etc/nginx/.htpasswd
  echo "NEW BASIC-AUTH PASSWORD (user 'ytv'): $PW"
fi

rm -f layer.tar
gtar --owner=0 --group=0 --numeric-owner -cf layer.tar etc

HYADES_SCRIPTS="${HYADES_SCRIPTS:-$HOME/.agents/skills/hyades-docker/scripts}"
HYADES_ENGINE=crane "$HYADES_SCRIPTS/hyades-registry" append --platform linux/amd64 \
  -b docker.io/library/nginx:alpine \
  -f layer.tar \
  -t forgejo.mit.edu/djbclark/youtube-tv-proxy:latest

rm -f layer.tar
echo "pushed forgejo.mit.edu/djbclark/youtube-tv-proxy:latest"
echo "apply on Hyades: scripts/hyades update djbclark-ytv   # or restart"
