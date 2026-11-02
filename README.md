# Sentinel Markets AI

Telegram-first AI market intelligence SaaS. Market analysis, risk signals, and AI-assisted monitoring for traders and investors.

The owner account is locked to `PAPER` execution. `PAPER_AGGRESSIVE_1000` uses $1,000 virtual
capital, a $100 Moscow-day stop, a $150 maximum drawdown, a $200 position cap, and at most three
long positions. The repository contains no live broker order endpoint.

## Architecture

```
Apps                     Libraries
┌─────────────┐         ┌──────────────────────┐
│ FastAPI API  │         │ sentinel_agents       │
│ (apps/api/)  │────────▶│ sentinel_data_providers│
│ Telegram Bot │         │ sentinel_shared       │
│ (apps/bot/)  │         └──────────────────────┘
│ Next.js Web  │
│ (apps/web/)  │
└─────────────┘
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full system design.

## Quick Start

### Prerequisites
- Python 3.12+
- `uv` package manager (on the Windows development machine use `py -m uv`)
- Docker Desktop (for PostgreSQL + Redis)

### Clone & Setup

```powershell
# Install dependencies
py -m uv sync --dev --no-install-project

# Copy environment config
cp .env.example .env
```

### Start Infrastructure

```powershell
docker compose up -d postgres redis
```

### Run Database Migrations

```powershell
cd apps/api
uv run alembic upgrade head
```

### Run the API

```powershell
py scripts/run_api.py --host 127.0.0.1 --port 8000
```

Verify it works:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

### Run the Telegram Bot

```powershell
# Set TELEGRAM_BOT_TOKEN in .env first
uv run python scripts/run_bot.py
```

### Run the Web Dashboard

```powershell
cd apps/web
npm install
npm run dev
```

## API Endpoints

### Health
| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Service health check |
| GET | `/api/v1/health` | Versioned health check |
| GET | `/api/v1/health/db` | Database health check |
| GET | `/api/v1/health/redis` | Redis health check |

### Market Data
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/brief` | Market brief with explicit fixture/current freshness metadata |
| GET | `/api/v1/analyze/{symbol}` | Symbol analysis with explicit provenance/freshness metadata |
| GET | `/api/v1/price/{symbol}` | Timestamped provider-backed price quote for supported symbols |

### Authentication
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/login` | Login with credentials |
| GET | `/api/v1/auth/me` | Current user info (requires JWT) |

### Owner paper account
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/paper/account` | Virtual cash, market value, equity, high-water mark |
| GET | `/api/v1/paper/risk` | Server-enforced `$100/$150/$200/3` limits and kill switches |
| POST | `/api/v1/paper/orders` | Atomic PAPER-only order, FIFO, ledger and reconciliation |
| GET | `/api/v1/paper/statistics` | Fill/mark-derived P&L and drawdown after virtual costs |
| GET | `/api/v1/paper/account/ledger` | Immutable double-entry hash chain |
| GET | `/api/v1/paper/reconciliation` | Latest cash/ledger/fill verification |
| GET | `/api/v1/pilot` | Owner-visible pilot attempts and evidence |
| POST | `/api/v1/pilot/run` | Owner manual test or internal scheduled worker run |
| GET | `/api/v1/system/status` | Paper lock and worker heartbeat |

### Subscriptions
### Subscriptions and entitlements

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/entitlements` | Current subject's server-authoritative feature access |
| POST | `/api/v1/subscription` | Create subscription (admin only) |
| GET | `/api/v1/subscription/{user_id}` | Get user subscription (admin only) |
| PUT | `/api/v1/subscription/{id}` | Update subscription status (admin only) |

### Payments
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/payments/webhook` | Disabled/fail-closed until provider webhook handling is verified |
| POST | `/api/v1/payments/create` | Authenticated but disabled/fail-closed; never fabricates checkout URLs |

### Monitoring
| Method | Path | Description |
|--------|------|-------------|
| GET | `/metrics` | Prometheus metrics |

## Development Commands

| Command | Description |
|---------|-------------|
| `make sync` | Install dependencies |
| `make test` | Run all tests |
| `make lint` | Lint with Ruff |
| `make format` | Format with Ruff |
| `make typecheck` | Type-check with mypy |
| `make api` | Start dev server |
| `make bot` | Run Telegram bot |

Run in CI order locally:

```powershell
py -m ruff format --check --no-cache .
py -m ruff check --no-cache .
py -m mypy apps/api apps/bot apps/worker packages --no-incremental
py -m pytest
```

## Environment Variables

Key groups (see `.env.example` for full list):

| Group | Variables |
|-------|-----------|
| App | `APP_ENV`, `APP_DEBUG`, `DEMO_MODE`, `TRADING_MODE=paper` |
| Infra | `DATABASE_URL`, `REDIS_URL` |
| Owner | `OWNER_EMAIL`, `PAPER_OWNER_ID`, `OWNER_PASSWORD_HASH`, `SECRET_KEY` |
| Paper risk | `PAPER_INITIAL_CAPITAL_USD`, `PAPER_DAILY_STOP_USD`, `PAPER_MAX_DRAWDOWN_USD` |
| Bot | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_OWNER_ID`, `OWNER_API_TOKEN` |
| Worker | `PILOT_INTERNAL_TOKEN`, `PILOT_API_BASE_URL`, `PILOT_TIMEZONE` |
| LLMs | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` |
| Data | Twelve Data, CoinGecko, Finnhub, FRED, Alpha Vantage keys |
| Payments | `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY` (reserved; payment endpoints remain disabled until verified integration) |
| Analytics | `POSTHOG_ENABLED`, `POSTHOG_PROJECT_API_KEY`, `POSTHOG_HOST` (disabled by default) |
| Secrets | `VAULT_ADDR`, `VAULT_TOKEN` (optional Vault integration) |

## Secrets Management
Secrets are resolved in priority order:
1. HashiCorp Vault (if `VAULT_ADDR` and `VAULT_TOKEN` are set)
2. Environment variables

## Project Status
- **Backend API**: ✅ Owner-only PAPER execution, risk, FIFO, ledger, reconciliation and pilot audit
- **Telegram Bot**: ✅ Owner-only `/paper`, `/risk`, `/pilot`, `/stats`, `/brief`, `/analyze`; no order commands
- **Web Dashboard**: ✅ API-backed owner login, PAPER-ticket, risk/statistics/audit views, mobile WCAG checks
- **Pilot Worker**: ✅ Moscow schedule, Redis NX lock and heartbeat; unavailable live evidence produces HOLD
- **Additional API surfaces**: read-only paper runtime status/ledger, watchlist, entitlements, and provenance-aware analysis.
- **Payments**: ⛔ Fail-closed; real provider API/webhook integration is not yet enabled

- **Monitoring**: ✅ Structured logging, Prometheus metrics, correlation IDs
- **Security**: ✅ Rate limiting, request size limits, security headers, client security boundary
- **CI/CD**: ✅ GitHub Actions with staging, production, and rollback

Real trading remains disabled regardless of P&L. After at least 30 valid paper sessions and 15
naturally closed paper trades the system may only produce a report for manual broker review.
