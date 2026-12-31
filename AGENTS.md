# Notes for AI sessions in `youtube-tv-proxy`

`CLAUDE.md` is a symlink to this file. Architecture, configuration, and installation are documented in [README.md](README.md) and [docs/INSTALL.md](docs/INSTALL.md).

## Rules

1. **Tests and lint.** Run unit tests with `python3 -B -m unittest discover -s tests` (stdlib only, no network). Run `shellcheck build.sh app/start.sh` and `zizmor --offline .` when editing scripts or GitHub Actions workflows.
2. **Secrets and public images.** Never commit `.gate_password`, `app/gate_hash.txt`, `app/gate_secret.txt`, `app/cert.pem`, or `app/key.pem`. Public images pushed to `ghcr.io/frdminc/youtube-tv-proxy` MUST use `YTV_BAKE_SECRETS=0` so no gate secrets or TLS keys enter public image layers; runtime deployments pass credentials via environment variables (`YTV_GATE_HASH_VAL` or `YTV_GATE_PASSWORD`, `YTV_GATE_SECRET_VAL`, `YTV_TLS_CERT_PEM`, `YTV_TLS_KEY_PEM`) or mounted files, or build a private image locally with `./build.sh`.
3. **CI builds.** `.github/workflows/ci.yml` runs on GitHub-hosted `ubuntu-latest`: lint/gitleaks/unit tests, local OCI tarball builds (`YTV_OUTPUT_TAR`) with live Docker HTTP/2 + `/gate` smoke tests, secret-backed build verification using repository Actions secrets on `master` / `workflow_dispatch`, and secret-free image publishing to `ghcr.io/frdminc/youtube-tv-proxy`.
4. **Canonical remote.** Push to `origin` (`https://github.com/frdminc/youtube-tv-proxy.git`).
