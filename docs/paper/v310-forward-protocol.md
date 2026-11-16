# Sentinel PAPER v3.10 — prospective cost-stressed challenger

**Status:** new independent PAPER research ledger, starting at $1,000 on its first
post-deployment run. It is NOT a continuation of v2.9, and historical trades must
never be imported, replayed into the ledger, fabricated, or backfilled.

## Audit basis (diagnostic only; not for selecting parameters)

Authoritative `paper-state/summary.json`, inspected 2026-11-16, blob
`44a4a917bd109170c83d00ee729b5d3092e74e0f`: v2.9 had 46 closed trades,
11 wins / 35 losses, net -$51.88, gross profit $6.39 / gross loss $58.28,
fees $9.25, COSTx2 -$61.13, DELAY -$25.95 and `max_drawdown` protection.
The fragment supports *poor observed expectancy* but does not support per-asset
attribution, a predictive model, or choosing optimal indicator cutoffs.

v2.9 is retired at the runtime entry gate. Do NOT clear its risk protection or
restart its ledger. Historical v2-v2.9 settings and accounts remain untouched.

## Pre-registered prospective method

- Assets: only existing 11 24/7 crypto markets, no retrospective promotion.
- Data: require 26 strictly ordered recent **live Kraken** observations (not
  CoinGecko warm-start rows), last sample no older than two hours; quote no
  older than two minutes. No future observations may influence a decision.
- Direction: trend regime, ADX at least 25, absolute trend score at least
  0.65, two confirmations, directional momentum and 3 persisted EMA alignments.
- Execution: full current bid/ask, spread at most 10 bps, at least 5x
  $100-notional depth available on BOTH entry and exit sides. The broker
  still has the final freshness, top-of-book, cash and risk checks.
- Cost proxy: four one-way commissions (2x the normal entry+exit fee) plus
  **two full spreads** (ordinary round-trip + one extra delayed-fill
  buffer). Require min(observed ATR%, 6-observation directional move) >=
  2x this combined adverse cost budget. ATR and recent momentum are
  *opportunity proxies*, never a guaranteed future move or proof of edge.
- Concentration: at most one crypto position, maximum 10% gross capital
  in a position, 0.1% requested stop risk, 0.3% account peak-drawdown stop.
  Exits are existing executable stops, lost regime, reversed trend or
  36-hour time stop; gap risk remains and is not hidden.
- A new account is created only from the actual live PAPER runtime. No money,
  real orders, broker auth or main-strategy threshold changes are authorized.

## Forward-only validation (no threshold tuning from trial outcomes)

Do not declare an improvement or winner until a pre-declared, untouched
future window contains at least 30 UTC days and 100 CLOSED trades with
complete immutable cost/entry/exit records. Check separately:
net realized and mark-to-market P/L, current and observed historical
drawdown, hit rate, turnover, per-trade expectancy, fees-to-gross-profit,
COSTx2 and DELAY, random control and CASH where persisted, plus missing
data and price staleness. Both COSTx2 and DELAY must remain positive
after costs, and drawdown must stay below the configured cap.
If the required sample is not reached, the answer is *inconclusive*.
No strategy parameters are changed based on these forward results.
Any future experiment must have a new version/ledger and new registration.

**Limitations:** current spread depth is not a forecast of future liquidity.
One-spread delay budget is a conservative contemporaneous proxy, NOT the
actual delayed execution result. The canonical DELAY report is calculated
only after closed trades, with no future prices at entry time. This
specification intentionally makes no claim of existing positive edge.
