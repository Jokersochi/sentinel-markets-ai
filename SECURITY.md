# Security Policy

## Reporting a Vulnerability

Do **not** open a public GitHub issue for security vulnerabilities, exposed secrets, or authentication/boundary bypasses.

Instead, report vulnerabilities privately using **GitHub Security Advisories** ("Report a vulnerability" under the repository **Security** tab):
https://github.com/Jokersochi/sentinel-markets-ai/security/advisories/new

Please include:
- A clear description of the vulnerability and its potential impact.
- Affected files, endpoints, workflows, or commit SHA.
- Minimal reproduction steps or a proof of concept (with all secrets redacted).

We aim to acknowledge reports within **72 hours** and provide a triage update or remediation plan shortly thereafter. Please allow reasonable time for a fix and coordinated disclosure before sharing details publicly.

## Canonical Security Invariants

All changes to this repository must preserve the invariants defined in [`docs/architecture/CANONICAL_ARCHITECTURE.md`](docs/architecture/CANONICAL_ARCHITECTURE.md) and [`docs/architecture/canonical-boundaries.json`](docs/architecture/canonical-boundaries.json):

### 1. PAPER-Only Execution
- `execution_mode` is `paper_only` and `real_orders_enabled` is always `false`.
- No live broker or exchange order-routing adapters may be introduced into the paper runtime.
- Enabling real-money execution is never a single environment flag change; it requires a separate architecture, risk, and security review.

### 2. Fail-Closed Data and Payment Boundaries
- **Market data**: Missing, stale, future-dated, or wide-spread quotes must fail closed and reject new entries (`PAPER_EQUITY_SNAPSHOT_MAX_AGE_SECONDS`, `PAPER_EQUITY_SNAPSHOT_MAX_SPREAD_BPS`, `PAPER_SNAPSHOT_HANDOFF_MAX_AGE_SECONDS`, `PAPER_SNAPSHOT_MIN_FRESH_ETFS`).
- **Payments**: Unverified or unconfigured payment webhook and checkout endpoints fail closed with HTTP `503`.
- **Portfolio protection**: Existing-position safety checks (hard stops, trailing stops, lifecycle exits) always execute before any new entry.

### 3. Untrusted Client Boundary
Web (`apps/web/`) and mobile (`apps/mobile/`) clients are strictly untrusted. Production client code must **not**:
- Embed API keys, service-role keys, private keys, bearer tokens, or database/payment credentials.
- Call privileged market-data, LLM, broker, or payment providers directly.
- Compute authoritative portfolio, PnL, or risk state on the client, or display simulated/mock prices as live truth.
- Enable HTTP `BODY` logging in production builds or use dangerous sinks (`dangerouslySetInnerHTML`, `eval(`).

This boundary is enforced automatically in CI by `scripts/check_client_boundary.py`.

### 4. Secret Hygiene
- Never commit `.env` files, API tokens, SSH keys, or credential dumps.
- Never paste secrets into GitHub issues, pull requests, workflow logs, or documentation.
- Production and staging deployments require secrets to be injected via environment variables or GitHub Secrets; weak defaults are prohibited in production configs.
- If a secret is accidentally committed or exposed, rotate/revoke it immediately before scrubbing git history.

## Automated Security Checks

CI (`.github/workflows/ci.yml`) runs:
- `python3 scripts/check_client_boundary.py` — untrusted client boundary and canonical manifest check.
- `uvx bandit -r apps packages -ll -x '**/tests/*'` — Python static security analysis (failing on MEDIUM/HIGH severity).
- Strict static typing (`mypy`) and linting (`ruff`) across `apps/api`, `apps/bot`, `apps/worker`, and `packages`.
