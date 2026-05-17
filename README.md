# Sentinel Markets AI

Telegram-first AI market intelligence SaaS. Market analysis, risk signals, and AI-assisted monitoring for traders and investors.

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
- `uv` package manager
- Docker Desktop (for PostgreSQL + Redis)

### Clone & Setup

```powershell
# Install dependencies
uv sync --dev --no-install-project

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
uv run python scripts/run_api.py --host 0.0.0.0 --port 8000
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
| GET | `/api/v1/brief` | Market brief with macro context |
| GET | `/api/v1/analyze/{symbol}` | AI analysis for a symbol |
| GET | `/api/v1/price/{symbol}` | Real-time price quote |

### Authentication
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/login` | Login with credentials |
| GET | `/api/v1/auth/me` | Current user info (requires JWT) |

### Subscriptions
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/subscription` | Create subscription |
| GET | `/api/v1/subscription/{user_id}` | Get user subscription |
| PUT | `/api/v1/subscription/{id}` | Update subscription status |

### Payments
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/payments/webhook` | YooKassa webhook |
| POST | `/api/v1/payments/create` | Create payment |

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
uv run ruff format --check .  && uv run ruff check .  && uv run mypy apps/api apps/bot packages && uv run pytest
```

## Environment Variables

Key groups (see `.env.example` for full list):

| Group | Variables |
|-------|-----------|
| App | `APP_ENV`, `APP_DEBUG`, `DEMO_MODE` |
| Infra | `DATABASE_URL`, `REDIS_URL` |
| Bot | `TELEGRAM_BOT_TOKEN` |
| LLMs | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` |
| Data | Twelve Data, CoinGecko, Finnhub, FRED, Alpha Vantage keys |
| Payments | `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY` |
| Secrets | `VAULT_ADDR`, `VAULT_TOKEN` (optional Vault integration) |

## Secrets Management
Secrets are resolved in priority order:
1. HashiCorp Vault (if `VAULT_ADDR` and `VAULT_TOKEN` are set)
2. Environment variables

## Project Status
- **Backend API**: ✅ Complete with JWT auth, health checks, market data
- **Telegram Bot**: ✅ MVP with /start, /brief, /analyze commands
- **Web Dashboard**: 🚧 In development (Next.js)
- **Payments**: ✅ YooKassa integration with webhook signature verification
- **Monitoring**: ✅ Structured logging, Prometheus metrics, correlation IDs
- **Security**: ✅ Rate limiting, request size limits, security headers
- **CI/CD**: ✅ GitHub Actions with staging, production, and rollback
