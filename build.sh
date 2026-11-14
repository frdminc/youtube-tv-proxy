#!/usr/bin/env bash
# Build the image VM-free on this Mac: append our nginx.conf as a layer onto
# nginx:alpine, push to forgejo.mit.edu. Hyades runs the result as microVM
# djbclark-ytv (https://djbclark-ytv.sipb.cloud -> container port 8080).
set -euo pipefail
cd "$(dirname "$0")"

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
