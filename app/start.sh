#!/bin/sh
# Container entrypoint: proxy.py (plain HTTP, loopback only) behind Caddy
# (TLS + HTTP/2) on the exposed port. busybox sh.
#
#  - Supports either files baked into /app (private local build.sh) or runtime
#    environment secrets (YTV_GATE_HASH_VAL or YTV_GATE_PASSWORD,
#    YTV_GATE_SECRET_VAL, YTV_TLS_CERT_PEM, YTV_TLS_KEY_PEM) for the secret-free
#    public GHCR image.
#  - proxy.py runs in a restart loop in the background
#  - caddy is exec'd in the foreground as PID 1: if it dies the container
#    exits and the supervisor restarts it
set -eu

export TLS=0 PORT=33734 BIND=127.0.0.1 PUBLIC_SCHEME=https
# YTV_HOST (host[:port], from the container's envs) names the public origin; its
# port is the one Caddy listens on and the one you put in exposeports.
case "${YTV_HOST:-}" in
  *:[0-9]*) export YTV_LISTEN="${YTV_HOST##*:}" ;;
esac
export XDG_DATA_HOME=/tmp/caddy-data XDG_CONFIG_HOME=/tmp/caddy-config

RUNTIME_SECRETS_DIR="${YTV_RUNTIME_SECRETS_DIR:-/tmp/ytv-secrets}"
need_runtime_dir=0
if [ ! -f "${GATE_HASH:-/app/gate_hash.txt}" ] && { [ -n "${YTV_GATE_HASH_VAL:-}" ] || [ -n "${YTV_GATE_PASSWORD:-}" ]; }; then
  need_runtime_dir=1
fi
if [ ! -f "${GATE_SECRET:-/app/gate_secret.txt}" ] && [ -n "${YTV_GATE_SECRET_VAL:-}" ]; then
  need_runtime_dir=1
fi
if { [ ! -f "${YTV_CERT:-/app/cert.pem}" ] || [ ! -f "${YTV_KEY:-/app/key.pem}" ]; } && [ -n "${YTV_TLS_CERT_PEM:-}" ] && [ -n "${YTV_TLS_KEY_PEM:-}" ]; then
  need_runtime_dir=1
fi

if [ "$need_runtime_dir" = 1 ]; then
  (umask 077 && mkdir -p "$RUNTIME_SECRETS_DIR")
  chmod 700 "$RUNTIME_SECRETS_DIR"

  if [ ! -f "${GATE_HASH:-/app/gate_hash.txt}" ]; then
    if [ -n "${YTV_GATE_HASH_VAL:-}" ]; then
      (umask 077 && printf '%s\n' "$YTV_GATE_HASH_VAL" > "$RUNTIME_SECRETS_DIR/gate_hash.txt")
      export GATE_HASH="$RUNTIME_SECRETS_DIR/gate_hash.txt"
    elif [ -n "${YTV_GATE_PASSWORD:-}" ]; then
      (umask 077 && python3 -c 'import hashlib, os; print(hashlib.sha256(os.environ["YTV_GATE_PASSWORD"].strip().encode()).hexdigest())' > "$RUNTIME_SECRETS_DIR/gate_hash.txt")
      export GATE_HASH="$RUNTIME_SECRETS_DIR/gate_hash.txt"
    fi
  fi

  if [ ! -f "${GATE_SECRET:-/app/gate_secret.txt}" ] && [ -n "${YTV_GATE_SECRET_VAL:-}" ]; then
    (umask 077 && printf '%s\n' "$YTV_GATE_SECRET_VAL" > "$RUNTIME_SECRETS_DIR/gate_secret.txt")
    export GATE_SECRET="$RUNTIME_SECRETS_DIR/gate_secret.txt"
  fi

  if { [ ! -f "${YTV_CERT:-/app/cert.pem}" ] || [ ! -f "${YTV_KEY:-/app/key.pem}" ]; } && [ -n "${YTV_TLS_CERT_PEM:-}" ] && [ -n "${YTV_TLS_KEY_PEM:-}" ]; then
    (umask 077 && printf '%s\n' "$YTV_TLS_CERT_PEM" > "$RUNTIME_SECRETS_DIR/cert.pem")
    (umask 077 && printf '%s\n' "$YTV_TLS_KEY_PEM" > "$RUNTIME_SECRETS_DIR/key.pem")
    export YTV_CERT="$RUNTIME_SECRETS_DIR/cert.pem"
    export YTV_KEY="$RUNTIME_SECRETS_DIR/key.pem"
  fi
fi

# Scrub raw secret values from the process environment before launching daemons.
unset YTV_GATE_PASSWORD YTV_GATE_HASH_VAL YTV_GATE_SECRET_VAL YTV_TLS_CERT_PEM YTV_TLS_KEY_PEM

if [ "${YTV_START_PREPARE_ONLY:-0}" = 1 ]; then
  exit 0
fi

(
  set +e
  while :; do
    python3 /app/proxy.py
    echo "start.sh: proxy.py exited ($?), restarting in 1s" >&2
    sleep 1
  done
) &

exec /usr/local/bin/caddy run --config /app/Caddyfile --adapter caddyfile
