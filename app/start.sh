#!/bin/sh
# Container entrypoint: proxy.py (plain HTTP, loopback only) behind Caddy
# (TLS + HTTP/2) on the exposed port. busybox sh.
#
#  - proxy.py runs in a restart loop in the background
#  - caddy is exec'd in the foreground as PID 1: if it dies the container
#    exits and Hyades restarts it
export TLS=0 PORT=33734 BIND=127.0.0.1 PUBLIC_SCHEME=https
# YTV_HOST (host[:port], from the microVM's envs) names the public origin; its
# port is the one Caddy listens on and the one you put in exposeports.
case "${YTV_HOST:-}" in
  *:[0-9]*) export YTV_LISTEN="${YTV_HOST##*:}" ;;
esac
export XDG_DATA_HOME=/tmp/caddy-data XDG_CONFIG_HOME=/tmp/caddy-config

(
  while :; do
    python3 /app/proxy.py
    echo "start.sh: proxy.py exited ($?), restarting in 1s" >&2
    sleep 1
  done
) &

exec /usr/local/bin/caddy run --config /app/Caddyfile --adapter caddyfile
