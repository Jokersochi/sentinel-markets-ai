# Deployment Guide

## Prerequisites

- Docker and Docker Compose installed
- GitHub repository with Actions enabled
- Server with SSH access (for traditional VPS deployment)
- Or Docker Hub account (for container registry deployment)

## Environment Variables

Create `.env` file in project root:

```env
# App
APP_ENV=production
APP_DEBUG=false
APP_NAME=Sentinel Markets AI
APP_VERSION=0.1.0

# Database
DATABASE_URL=postgresql://user:password@localhost:5432/sentinel_markets
POSTGRES_DB=sentinel_markets
POSTGRES_USER=user
POSTGRES_PASSWORD=secure_password

# Redis
REDIS_URL=redis://:password@localhost:6379/0
REDIS_PASSWORD=secure_password

# Telegram Bot
TELEGRAM_BOT_TOKEN=your_telegram_bot_token

# JWT
SECRET_KEY=your_very_secure_secret_key_here
ALGORITHM=HS256

# Market Data APIs (optional, falls back to mocks)
TWELVE_DATA_API_KEY=your_twelve_data_key
COINGECKO_API_KEY=your_coingecko_key

# Payments
YOOKASSA_SHOP_ID=your_shop_id
YOOKASSA_SECRET_KEY=your_secret_key
```

## GitHub Actions Deployment

### 1. Add Secrets to GitHub

Go to: `Settings` → `Secrets and variables` → `Actions` → `New repository secret`

Add these secrets:

| Secret Name | Description |
|-------------|-------------|
| `DOCKER_USERNAME` | Docker Hub username |
| `DOCKER_PASSWORD` | Docker Hub password or access token |
| `DEPLOY_HOST` | Server IP address or domain |
| `DEPLOY_USER` | SSH username (e.g., `ubuntu`) |
| `DEPLOY_SSH_KEY` | SSH private key (entire contents of `~/.ssh/id_rsa`) |

### 2. Server Setup (for VPS deployment)

On your server:

```bash
# Create project directory
mkdir -p /opt/sentinel-markets-ai
cd /opt/sentinel-markets-ai

# Copy files or clone repo
git clone https://github.com/your-username/sentinel-markets-ai.git .

# Create .env file
cp .env.example .env
nano .env  # Edit with real values

# Deploy using docker compose
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d

# Check status
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f
```

### 3. Manual Deployment (without GitHub Actions)

```bash
# Build images locally
docker build -f apps/api/Dockerfile -t sentinel-api:latest .
docker build -f apps/bot/Dockerfile -t sentinel-bot:latest .

# Push to registry (optional)
docker tag sentinel-api:latest your-username/sentinel-api:latest
docker push your-username/sentinel-api:latest

# Deploy
docker compose -f docker-compose.prod.yml up -d
```

## Health Checks

After deployment, verify services are running:

```bash
# API health
curl http://localhost:8000/health

# Database health
curl http://localhost:8000/api/v1/health/db

# Redis health  
curl http://localhost:8000/api/v1/health/redis
```

## Monitoring

```bash
# View logs
docker compose -f docker-compose.prod.yml logs -f

# Check resource usage
docker stats

# Restart services
docker compose -f docker-compose.prod.yml restart
```

## Rollback

```bash
# Stop current version
docker compose -f docker-compose.prod.yml down

# Start previous version (tag specific version in docker compose)
docker compose -f docker-compose.prod.yml up -d
```

## Security Checklist

- [ ] Change all default passwords
- [ ] Set `APP_DEBUG=false`
- [ ] Use strong `SECRET_KEY` (generate with `openssl rand -hex 32`)
- [ ] Configure firewall (allow only 80, 443, 22)
- [ ] Set up SSL/TLS certificates (Let's Encrypt)
- [ ] Regularly update dependencies
- [ ] Monitor logs for suspicious activity

## Vercel Preview & Monorepo Policy

Both Vercel projects (`sentinel-markets-ai-web` and `sentinel-markets-ai-preview`) use `Root Directory = apps/web`.

- **Orphan PAPER branches (`paper-state`, `paper-market-data`):** Disabled via `git.deploymentEnabled` in both root `vercel.json` and `apps/web/vercel.json`. The orphan publish workflows copy root `vercel.json` (which intentionally omits `ignoreCommand`) so those branches never reference a missing script.
- **Backend-only PRs & commits:** `apps/web/vercel.json` runs `sh ./scripts/vercel-ignore-build.sh`. It exits `0` (skip build) when nothing under `apps/web` changed since `VERCEL_GIT_PREVIOUS_SHA`, and exits `1` (proceed with build) on production, missing SHAs, shallow clones, or any `git diff` error.
- **Standalone output:** `apps/web/next.config.js` enables `output: 'standalone'` for Docker builds only and omits it when `process.env.VERCEL` is set so Vercel uses its native Next.js adapter.
- **Troubleshooting `"Deployment was blocked"`:** If GitHub commit statuses show `state=failure` with `description="Deployment was blocked"` immediately after push (before any build starts), verify in the Vercel dashboard (`Settings → Git`, billing/usage limits, and author-email association under the Hobby plan) whether the project/team is blocked externally, and consider consolidating the duplicate `sentinel-markets-ai-web` / `sentinel-markets-ai-preview` projects if only one is needed.

