# Contributing

Thanks for helping improve Dockigraph. Focused, reproducible contributions are easiest to review.

## Before opening an issue

- Search existing issues and documentation.
- Include the project version/commit, operating system, Python version, steps to reproduce and relevant redacted logs.
- Never attach production databases, user uploads, session tokens, passwords, private keys or personal information.

## Before opening a pull request

1. Explain the problem and the intended behavior.
2. Keep changes scoped; avoid unrelated formatting or generated-file churn.
3. Add or update tests for behavior changes where practical.
4. Run the relevant tests in an isolated environment. Top-level `test_*.py` scripts may start local services and should not be run against production data.
5. Check that no secrets, local `.env` files, databases, certificates, APKs or signing keys are included.
6. Update user/developer documentation when commands, configuration or behavior changes.

## Project conventions

- Preserve the Persian RTL experience and keep user-facing messages consistent with the existing interface.
- Avoid adding remote CDNs or external runtime dependencies without a clear reason; the project currently bundles many frontend assets locally.
- Follow the security and architecture guidance in `DEVELOPER_GUIDE.md` and `SECURITY.md`.
- Do not change historical migrations in place; add a new migration when the relevant service uses migrations.

## Pull request checklist

- [ ] The change is scoped and explained.
- [ ] Relevant tests/checks were run, or the reason they could not be run is stated.
- [ ] Documentation is updated where needed.
- [ ] No credentials, user data or generated runtime artifacts are committed.
