# Sentinel Markets AI — Project Order

This document is the single source of truth for turning the current demo backend into a production-ready MVP.

## 1. Current Repository Status

The repository already has a useful early foundation:

- FastAPI application factory under `apps/api/app/main.py`.
- Versioned API router under `apps/api/app/api/v1/`.
- Health endpoint and structured API errors.
- Demo market endpoints: `/brief` and `/analyze/{symbol}`.
- Mock market, news, and macro providers.
- Shared analytics disclaimer.
- Telegram bot skeleton.
- PostgreSQL and Redis local infrastructure via Docker Compose.
- CI workflow for formatting, linting, type checking, and tests.

Current product state: **demo-mode backend skeleton**.

The code is not yet a production trading, investing, or paid analytics product. It must remain clearly positioned as analytical/educational until legal, data licensing, risk disclosure, and compliance checks are finished.

## 2. Main Gaps

### Product gaps

- No user model.
- No watchlists per user.
- No alerts.
- No paid subscription logic.
- No onboarding flow.
- No dashboard.
- No real Telegram bot command flow.

### Data gaps

- Market data is mocked.
- News is mocked.
- Macro data is mocked.
- No provider failover.
- No provider freshness timestamps.
- No caching policy.
- No source licensing registry.

### Backend gaps

- No database models.
- No migrations.
- No repositories/data access layer.
- No authentication.
- No rate limiting.
- No background jobs.
- No observability.
- No production settings validation.

### AI gaps

- No LLM integration.
- No prompt contracts.
- No risk classification engine.
- No hallucination guardrails.
- No source attribution in generated analysis.
- No evaluation tests for AI outputs.

### Legal/commercial gaps

- No offer/terms.
- No privacy policy.
- No risk disclosure.
- No payment provider integration.
- No refund/cancellation policy.
- No jurisdiction-specific compliance checklist.

## 3. Correct Execution Order

### Phase 0 — Clean project baseline

Goal: make the repository understandable, testable, and ready for agents.

Deliverables:

- Keep README accurate.
- Keep this project order document updated.
- Create GitHub Issues for each major phase.
- Make sure `uv sync --dev --no-install-project`, tests, ruff, and mypy are the default quality gate.

Definition of done:

- A new developer or Codex agent can understand the project in under 10 minutes.
- Every next step exists as a concrete GitHub Issue.

### Phase 1 — Backend hardening

Goal: make the existing FastAPI backend robust before adding features.

Deliverables:

- Stable API structure.
- Test coverage for `/health`, `/brief`, `/analyze/{symbol}`, and errors.
- Strict settings validation for local/test/staging/production.
- Standard response envelope decision: either keep direct schemas or introduce unified envelopes.
- OpenAPI documentation cleanup.

Definition of done:

- CI passes on every PR.
- Demo API can run locally with one command.
- Unknown symbols return stable structured errors.

### Phase 2 — Real data provider layer

Goal: replace mock-only data with pluggable live providers while keeping mocks for tests.

Recommended provider order:

1. Crypto prices: CoinGecko or CoinMarketCap.
2. Equities/ETFs: Twelve Data, Polygon, Alpha Vantage, or Financial Modeling Prep.
3. Macro: FRED, Nasdaq Data Link, Trading Economics, or provider-specific endpoints.
4. News: NewsAPI, GDELT, Benzinga, Finnhub, or licensed RSS sources.

Deliverables:

- Provider interfaces with freshness, latency, and source metadata.
- Mock provider remains deterministic for tests.
- Provider registry.
- Provider timeout/retry policy.
- Cache keys for quotes, headlines, and macro snapshots.

Definition of done:

- API responses expose `source`, `freshness`, and `mode`.
- App can operate in `mock`, `live`, and `hybrid` modes.

### Phase 3 — Persistence and user state

Goal: make the product remember users, watchlists, alerts, and analysis history.

Deliverables:

- PostgreSQL models.
- Migration tool, preferably Alembic.
- User table.
- Watchlist table.
- Alert rules table.
- Analysis history table.
- Redis cache service.

Definition of done:

- User can create a watchlist.
- API can store and retrieve analysis history.
- Redis cache reduces repeated provider calls.

### Phase 4 — AI intelligence engine

Goal: turn raw data into useful, safe, explainable analysis.

Deliverables:

- LLM service abstraction.
- Prompt templates for daily brief, single symbol analysis, risk alert, and scenario analysis.
- Source-grounded output format.
- Risk score model.
- Confidence score model.
- Refusal/limitation rules for investment advice.
- Snapshot-based analysis so generated content can be audited later.

Definition of done:

- Every AI answer includes sources, timestamp, risk disclaimer, and confidence.
- AI does not give direct personalized investment instructions.

### Phase 5 — Telegram MVP

Goal: give users immediate value without waiting for a web dashboard.

Core commands:

- `/start` — onboarding and disclaimer.
- `/brief` — daily market brief.
- `/analyze BTC` — symbol analysis.
- `/watch BTC ETH NVDA` — set watchlist.
- `/alerts` — manage alert rules.
- `/status` — account and provider status.

Deliverables:

- Telegram token management.
- Access control.
- Rate limits.
- User linking.
- Safe message formatting.
- Error handling.

Definition of done:

- A real user can get a useful market brief from Telegram in under 30 seconds.

### Phase 6 — Web dashboard MVP

Goal: create a paid-product interface.

Recommended stack:

- Frontend: Next.js.
- UI: shadcn/ui or similar component system.
- Charts: TradingView widget, lightweight-charts, or Recharts.
- Auth: Clerk, Auth.js, Supabase Auth, or custom JWT.

Core screens:

- Login.
- Dashboard.
- Watchlist.
- Symbol analysis.
- Alerts.
- Billing.
- Legal/disclaimer pages.

Definition of done:

- User can log in, manage watchlist, view analysis, and see subscription status.

### Phase 7 — Payments and legal pack

Goal: make monetization possible without creating unnecessary legal risk.

Deliverables:

- Pricing tiers.
- Payment provider integration.
- Terms/offer.
- Privacy policy.
- Risk disclosure.
- Data source licensing notes.
- Refund/cancellation policy.

Recommended first monetization model:

- Free: delayed/demo brief and limited watchlist.
- Pro: real-time/fresher brief, more symbols, Telegram alerts.
- Business: multi-user workspace, custom watchlists, priority alerts.

Definition of done:

- User can subscribe, cancel, and clearly understand product limitations.

### Phase 8 — Production deployment

Goal: ship a stable MVP.

Deliverables:

- Dockerfile.
- Production docker-compose or cloud deployment manifest.
- Environment variable validation.
- Secrets handling.
- Structured logging.
- Error monitoring.
- Uptime checks.
- Backups.
- Basic admin runbook.

Definition of done:

- Production has health checks, logs, backups, and rollback path.

## 4. Recommended MVP Scope

The first sellable MVP should be intentionally narrow:

- Telegram-first market intelligence assistant.
- Asset universe: BTC, ETH, SOL, SPY, QQQ, NVDA, AAPL, XAU/USD, WTI, EUR/USD.
- Daily brief.
- Single-symbol analysis.
- Watchlist.
- Simple alerts.
- Legal disclaimers.
- Basic subscription.

Avoid in MVP:

- Automated trading.
- Broker integration.
- Personalized investment recommendations.
- Complex portfolio optimization.
- Social trading.
- Public leaderboards.

## 5. Quality Gate

Every code change must pass:

```powershell
uv sync --dev --no-install-project
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy apps/api apps/bot packages
```

## 6. Agent Execution Rules

For Codex/Cursor agents:

1. Work one GitHub Issue at a time.
2. Do not rewrite unrelated files.
3. Add or update tests with every backend change.
4. Preserve mock providers for deterministic tests.
5. Never hardcode API keys.
6. Add env vars to `.env.example` when needed.
7. Keep investment-risk wording conservative.
8. Avoid direct personalized financial advice.
9. Prefer small PRs.
10. Keep README and this document updated when architecture changes.

## 7. Immediate Next Actions

1. Add missing tests for current endpoints.
2. Add `.env.example`.
3. Add provider metadata fields to response schemas.
4. Add live provider abstraction without wiring paid keys yet.
5. Add database migration foundation.
6. Implement Telegram `/start`, `/brief`, and `/analyze`.
7. Draft legal pages before accepting payment.
8. Add deployment files only after backend and bot MVP are stable.
