# Security Policy

## Reporting a Vulnerability

Please report security vulnerabilities privately through GitHub Private Vulnerability Reporting:

https://github.com/frdminc/youtube-tv-proxy/security/advisories/new

Do not open public issues or pull requests for undisclosed security vulnerabilities.

## Deployment Security Notes

- Never commit `.gate_password`, `app/gate_hash.txt`, `app/gate_secret.txt`, `app/cert.pem`, or `app/key.pem`, and never publish an OCI image containing private keys or gate secrets to a public container registry.
- Public images published to `ghcr.io/frdminc/youtube-tv-proxy` are built with `YTV_BAKE_SECRETS=0` and receive gate credentials and TLS certificates at runtime via environment variables or mounted files.
- Treat runtime request logs (`req.log`) as sensitive data and purge them regularly.
