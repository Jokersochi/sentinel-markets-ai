# Sentinel Strategy Lab

Deterministic paper-trading laboratory for the forward experiments `v2` through `v2.8`.

## Safety boundary

This package has **no exchange or broker order API**. `PaperBroker` only mutates in-memory paper accounts and writes audit events through the ledger. Market-data adapters may supply quotes/features, but real order routing must remain outside this package.

## Components

- `models.py` — quotes, features, decisions, accounts, positions and fills.
- `quality.py` — freshness, market-open, spread and top-of-book liquidity gates.
- `risk.py` — position sizing and account protection thresholds.
- `broker.py` — bid/ask paper fills, fees, stops and gap-aware exits.
- `ledger.py` — SQLite account checkpoints and append-only SHA-256 event chain.
- `strategies.py` — frozen policy registry for control `v2` and experiments `v2.1`–`v2.8`.
- `engine.py` — risk-sized execution, atomic two-leg pairs, stop processing and checkpoints.

## Persistence

`SQLiteLedger` is durable as long as its database path is on persistent storage. In Docker/production, mount the ledger path on a persistent volume. A later PostgreSQL adapter can implement the same event/state semantics without changing strategy logic.

The ledger stores:

1. append-only events linked by `previous_hash -> record_hash`;
2. per-strategy account checkpoints protected by a state hash;
3. exact positions, cash, fees and realized P/L required to restore a paper account.

Use `verify_chain()` before trusting a restored experiment. If state integrity fails, the caller must fail closed and make no new paper trades.

## Strategy matrix

| Version | Purpose |
|---|---|
| v2 | strict conservative control |
| v2.1 | balanced active / probe entries |
| v2.2 | trend and volatility breakout |
| v2.3 | range / mean reversion |
| v2.4 | cross-asset relative strength |
| v2.5 | volatility-adaptive sizing |
| v2.6 | market-neutral pairs |
| v2.7 | deterministic random control |
| v2.8 | diversified global rotation |

The active forward parameters must not be optimized using their own observed results. Improvements should start as a new separately timestamped experiment.

## Tests

The repository test suite includes functional coverage for:

- stale quotes and stale crypto trades;
- closed ETF markets;
- wide spreads and insufficient displayed liquidity;
- buy-at-ask / sell-at-bid execution;
- gap-through-stop behavior;
- risk/notional caps;
- strategy separation;
- deterministic random control;
- global-rotation minimum universe;
- SQLite restore and hash-chain verification;
- stale-position fail-closed behavior;
- atomic pair entry.

Run:

```bash
py -m pytest packages/agents/sentinel_agents/tests/test_strategy_lab.py -v
py -m ruff check .
py -m ruff format --check .
py -m mypy apps/api apps/bot packages
```
