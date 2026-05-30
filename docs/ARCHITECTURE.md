# Sentinel Markets AI — Architecture

## System Overview

```
┌─────────────────────────────────────────────────────────┐
│                    Telegram Bot (apps/bot/)              │
│              aiogram polling, /start, /brief             │
└────────────────────┬────────────────────────────────────┘
                     │ HTTP (internal)
                     ▼
┌─────────────────────────────────────────────────────────┐
│                  FastAPI Backend (apps/api/)             │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐   │
│  │  Auth    │ │ Market   │ │ Payments │ │ Monitoring│   │
│  │  JWT,RBAC│ │ Analysis │ │ YooKassa │ │Metrics,Log│   │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘   │
└────┬──────────────────────────┬─────────────────────────┘
     │                          │
     ▼                          ▼
┌──────────┐            ┌──────────────┐
│PostgreSQL│            │    Redis     │
│ 16       │            │    7         │
└──────────┘            └──────────────┘

┌─────────────────────────────────────────────────────────┐
│                  Next.js Dashboard (apps/web/)           │
│   Dashboard │ Portfolio │ Alerts │ Subscription pages    │
│   Proxies /api/* → FastAPI backend                       │
└─────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│              Shared Libraries (packages/)                │
│  agents/       - AI agent orchestration                 │
│  data_providers/- Market data (CoinGecko, Twelve, Finn) │
│  shared/       - Disclaimers, cross-cutting utilities   │
└─────────────────────────────────────────────────────────┘
```

## Layer Architecture

### API Layer (`apps/api/app/api/v1/`)
- `auth.py` — JWT authentication and user identity
- `health.py` — Health checks for service, DB, Redis
- `market.py` — Market data, analysis, price endpoints
- `metrics.py` — Prometheus `/metrics` endpoint
- `payments.py` — YooKassa webhook and payment creation
- `subscription.py` — Subscription CRUD
- `router.py` — Aggregates all V1 routers

### Core Layer (`apps/api/app/core/`)
- `config.py` — Pydantic settings with Vault/env fallback
- `secrets.py` — Vault-first secret resolution
- `logging.py` — Structlog JSON logging
- `middleware.py` — Correlation IDs, security headers, size limits
- `rate_limit.py` — In-memory sliding window rate limiter
- `security.py` — JWT create/decode utilities
- `errors.py` — Structured error responses

### Data Layer (`apps/api/app/db/`)
- `base.py` — SQLAlchemy declarative base
- `session.py` — Async engine and session factory

### Models (`apps/api/app/models/`)
- `user.py` — User model (telegram_id, email, premium status)
- `subscription.py` — Subscription model (plan, status, expiry)

## Data Flow

### Market Data Flow
```
User Request → API Endpoint → Data Provider → External API
                                    ↓
                              Cache (optional)
                                    ↓
                              JSON Response
```

### Payment Flow
```
User → YooKassa Checkout → Payment Success → Webhook
                                                    ↓
                                              FastAPI Webhook
                                                    ↓
                                          Verify Signature
                                                    ↓
                                          Update Subscription
```

### Authentication Flow
```
Client → POST /auth/login → JWT Token → Bearer Auth
                                              ↓
                                        Middleware Verify
                                              ↓
                                        Protected Route
```

## Rate Limiting
- Per-endpoint sliding window counters (in-memory)
- Default: 60 requests per 60 seconds
- Configurable per route via `RateLimitMiddleware`

## Secrets Management
```
get_secret(key) → Vault (if configured) → env var → None
```

## Deployment
- Docker Compose for local dev (PostgreSQL + Redis)
- GitHub Actions CI/CD pipeline
- Staging: `develop` branch → auto-deploy
- Production: `main` branch → manual approval required
- Health checks after deployment, auto-rollback on failure

## Monitoring
- Prometheus metrics at `/metrics`
- Structured JSON logging via structlog
- Correlation ID propagation across requests
