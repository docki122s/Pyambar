# Security Policy

## Scope and status

Dockigraph is a self-hosted messaging application that stores account data, messages and uploaded media. The source repository includes security-related tests, but the project has **not** been independently audited. Do not assume that a passing test suite proves the system is secure or suitable for handling sensitive information.

## Supported versions

Security fixes should target the latest published source version. Older snapshots may not receive fixes.

## Reporting a vulnerability

Please do not publish exploitable details, credentials, private messages, database files or personal data in a public issue. Until a private security contact is configured for this repository, avoid posting sensitive proof-of-concept material publicly. Open a minimal issue asking for a private reporting channel, without including exploit details, or contact the repository owner through a verified private channel.

Include the affected component, version/commit, deployment conditions, impact and safe reproduction steps. Do not test against systems you do not own or have permission to assess.

## Deployment checklist

- Use unique, strong administrator credentials and random secrets.
- Use publicly trusted TLS for internet-facing deployments; the development launcher may generate a self-signed certificate.
- Put services behind a reviewed reverse proxy and firewall; expose only the endpoints that are required.
- Keep runtime data, `.env` files, certificates, signing keys, logs and backups out of version control.
- Restrict file-system permissions on runtime directories and backups.
- Keep Python and third-party dependencies patched.
- Back up databases and uploads, and test restoration procedures.
- Review authentication, authorization, session handling, file upload/download paths, SSO boundaries and rate limits before production use.
