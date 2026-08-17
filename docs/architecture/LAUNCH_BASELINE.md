# Sentinel Markets AI — Launch Baseline

## Meaning of launch in the current phase

The current launch target is a verifiable paper/beta system. It is not real-money trading.

A paper/beta launch is ready when the server code can ingest current data, run the strategies, enforce risk and lifecycle rules, persist an auditable virtual account, expose/report results, and pass CI without fabricating unavailable infrastructure.

## Verified internal baseline

| Area | Status | Evidence/behavior |
|---|---|---|
| Backend quality gate | Ready | format, lint, strict mypy and pytest are required in CI |
| Paper execution | Ready | paper broker only; no real broker/exchange orders |
| Persistent pilot state | Ready | SQLite snapshot restored/published through `paper-state` |
| Market warm start | Ready for crypto pilot | bounded CoinGecko history for BTC/ETH/SOL |
| Strategy comparison | Ready | independent v2..v2.8 accounts and ROI/trade analytics |
| Initial-risk analytics | Ready | immutable initial risk and R-multiple for new trades |
| Data-quality gates | Ready | stale/wide/closed-market checks before new entries |
| Hard stops | Ready | executable bid/ask-based virtual close |
| Lifecycle exits | Ready | strategy-aware exits and time stops |
| Pair safety | Ready | linked pair legs close together |
| Trend trailing | Ready | +1R break-even and +1.5R 2xATR tightening for eligible trend entries |
| Portfolio protection | Ready | persistent daily/weekly/max-drawdown protection |
| Ledger integrity | Ready | SHA-256 hash chain verified before state publication |
| Runtime post-merge check | Ready | paper pilot triggers when runtime/provider code changes |
| Production deploy preflight | Ready | missing production configuration causes safe skip, not false deploy/rollback |
| Mobile security boundary | Required by CI | untrusted clients cannot own secrets or authoritative fake-live state |

## External blockers — not code defects

The following are intentionally not faked inside the repository:

1. **Dedicated production host/VPS and deployment secrets.** Until these exist, production deployment must remain a safe skip.
2. **Dedicated Sentinel production database.** Do not reuse a database owned by another project.
3. **Equity-provider credentials** such as Finnhub or Twelve Data if the automated runtime is expanded beyond the keyless crypto pilot.
4. **Verified public production URL** with real health/smoke validation.
5. **Any future live brokerage/exchange integration.** This is outside the current paper launch and requires a separate approval/security/risk project.

## Release gates

Before calling a paper/beta release healthy:

- `main` CI is green;
- latest Hourly Paper Pilot completed without runtime errors;
- ledger hash chain verifies;
- `real_orders_enabled=false`;
- no risk-protection state is being silently ignored;
- current market-data universe is accurately described;
- no client secret or simulated-live violation is present;
- deployment status is stated truthfully: running only where a real endpoint is verified.

## Promotion policy for strategy changes

Do not promote a strategy because of a few winning trades.

A challenger should earn promotion only after a forward/out-of-sample record with realistic costs, sufficient trades/regimes, drawdown review, and robustness testing. Entry thresholds must not be lowered just to increase activity.

## Definition of done for internal engineering

Internal code-side P0 work is complete when the canonical architecture, runtime safety, auditability, risk protection, client boundary, and CI enforcement are all present and green. At that point only the external blockers above should prevent a full hosted beta deployment.
