# Sentinel Markets AI — Canonical Architecture

## Canonical repository

`Jokersochi/sentinel-markets-ai` is the canonical server, automation, paper-trading, API, bot, and web repository for Sentinel Markets AI.

The canonical runtime is server-side. Mobile clients are untrusted presentation clients and must never become a second source of market truth, portfolio state, risk state, or execution logic.

## Runtime boundaries

### Applications

- `apps/api/` — FastAPI API, authentication, health, paper status/reporting, payments and server workers.
- `apps/bot/` — Telegram client of the server-side product.
- `apps/web/` — web dashboard/client.

### Shared packages

- `packages/agents/` — strategy lab, paper broker, risk engine, lifecycle exits, trailing stops, runtime orchestration and hash-chained paper ledger.
- `packages/data_providers/` — server-side market-data providers.
- `packages/shared/` — cross-cutting shared utilities and disclaimers.

## Canonical paper-runtime pipeline

```text
External market data
  -> server-side provider adapters
  -> CompositeMarketDataGateway
  -> persisted observations/history
  -> FeatureBuilder
  -> strategy decisions v2..v2.8
  -> persistent portfolio risk protection
  -> hard-stop processing
  -> trend-only break-even / ATR stop tightening
  -> strategy lifecycle exits
  -> PaperBroker only
  -> hash-chained ledger + account state
  -> paper report / API / GitHub summary
```

Execution ordering is intentional. Portfolio protection and existing-position safety run before any new entry.

## Paper execution boundary

The current experiment is paper-only.

- Starting strategy equity is virtual.
- No real broker or exchange order adapter is part of the paper runtime.
- `real_orders_enabled` is always `false` in the persisted paper report.
- Paper BUY fills use the configured virtual execution model; no real funds move.
- Real-money trading is not a launch criterion for the current phase.

Any future live-execution project requires a separate security/risk review and must not be enabled by changing a single environment flag inside the paper worker.

## State and persistence

### Current pilot

The GitHub Actions paper pilot persists a SQLite snapshot on the dedicated `paper-state` branch. The branch is force-replaced with the latest state and report; it is operational pilot state, not a production database or a source-code branch.

### Production target

The server-side persistence target is PostgreSQL. Production deployment remains blocked until dedicated Sentinel infrastructure and secrets exist. Do not reuse another project's database.

## Risk controls

Each strategy has independent paper state and risk limits. The runtime includes:

- per-trade risk sizing and notional caps;
- executable-data quality checks;
- daily and weekly loss protection;
- maximum drawdown protection;
- latched protection state persisted across hourly runs;
- hard stops;
- strategy-aware lifecycle exits;
- atomic pair close behavior;
- trend-only break-even and ATR trailing stops;
- immutable initial risk and R-multiple analytics;
- hash-chain verification before publishing paper state.

## Mobile/client trust boundary

Mobile and browser applications are untrusted clients.

They may:
- authenticate to the Sentinel API;
- request server-computed market analysis and paper state;
- render data returned by the server;
- store non-sensitive UI preferences locally.

They may not:
- contain provider, broker, LLM, payment, database, or server secrets;
- call market providers or brokers with privileged credentials;
- calculate authoritative portfolio/PnL/risk state independently of the server;
- present generated/mock/simulated prices as live server truth;
- enable HTTP BODY logging in production source;
- bypass server-side risk or execution controls.

The CI client-boundary check enforces the highest-risk parts of this rule for Android/mobile source.

## External dependency boundary

Server-side integrations include market-data providers and optional infrastructure services. Their credentials belong in server-side secret storage/environment configuration only.

The keyless CoinGecko path is sufficient for the current low-volume crypto paper pilot. Equity expansion and production hosting require dedicated external credentials/infrastructure and are tracked as external blockers rather than faked inside the client.

## Source of truth

For runtime behavior, source code + tests + the verified paper ledger are authoritative. Documentation must not claim a deployment, provider, strategy result, or production capability that is not verifiably active.
