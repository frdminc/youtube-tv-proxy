#!/usr/bin/env python3
"""Create or refresh the /gate secrets. Called by build.sh; never prints them.

  .gate_password        plaintext /gate password (repo root, mode 0600)
  app/gate_hash.txt     sha256 hex of the password   (baked into the image)
  app/gate_secret.txt   random cookie secret          (baked into the image)

All three are gitignored. Missing files are generated; present ones are kept
(the hash is always re-derived from the password). --rotate discards the
password and the cookie secret first, so the next run mints both anew: the
password changes and every issued gate cookie stops working.
"""
import hashlib
import os
import secrets
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PASSWORD = os.path.join(ROOT, ".gate_password")
HASH = os.path.join(ROOT, "app", "gate_hash.txt")
SECRET = os.path.join(ROOT, "app", "gate_secret.txt")


def write_private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text + "\n")
    os.chmod(path, 0o600)


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


def main(argv):
    if "--rotate" in argv:
        for p in (PASSWORD, SECRET):
            if os.path.exists(p):
                os.remove(p)
    states = []
    pw = read(PASSWORD)
    if not pw:
        pw = secrets.token_urlsafe(18)
        write_private(PASSWORD, pw)
        states.append("password created")
    else:
        states.append("password kept")
    write_private(HASH, hashlib.sha256(pw.encode()).hexdigest())
    if not read(SECRET):
        write_private(SECRET, secrets.token_urlsafe(32))
        states.append("cookie secret created")
    else:
        states.append("cookie secret kept")
    print("gate: " + ", ".join(states) + " (hash written)")


if __name__ == "__main__":
    main(sys.argv[1:])
