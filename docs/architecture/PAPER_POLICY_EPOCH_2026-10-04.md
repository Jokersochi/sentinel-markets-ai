# PAPER policy epoch — 2026-10-04

## Scope

This policy applies forward-only to new virtual PAPER decisions after activation.
It never rewrites, rescales, reconstructs, or backfills historical trades.
Real-money execution remains disabled.

## Per-order notional ceiling

Every individual PAPER broker order is capped at **$300 USD notional**.

- A strategy may request less than $300; the broker preserves the smaller size.
- A strategy request above $300 is clamped to $300 before quantity, fees, liquidity checks, and persistence.
- Existing strategy risk, cash, spread, liquidity, stop-risk, and portfolio gates may produce a lower size.
- The policy does not force trades and does not force strategies to use the full $300.

## Forward trading universe

The original 19-symbol v2-v2.8 universe remains preserved as `FROZEN_V28_UNIVERSE` for historical audit/replay.
The active forward `DEFAULT_UNIVERSE` contains 39 unique instruments.

### Historical core (19)
BTC/USD, ETH/USD, SOL/USD, SPY, QQQ, IWM, DIA, XLK, XLF, XLE, XLV, GLD, SLV, GDX, TLT, HYG, LQD, EEM, USO.

### Added crypto (8)
LINK/USD, AVAX/USD, XRP/USD, ADA/USD, DOGE/USD, LTC/USD, BCH/USD, DOT/USD.

### Added ETFs / FX proxies / sectors (12)
UUP, FXE, FXY, SMH, XBI, KRE, VNQ, XLI, XLP, XLY, XLB, XLU.

## Strategy behavior

The expanded active universe is available to the runtime and to strategies that rank or scan the general universe.
Strategy-specific semantics remain intact: for example, CONTROL continues to be a BTC/ETH control strategy and PAIRS continues to use its defined BTC/ETH relationship unless separately versioned later.

## Safety and integrity

- PAPER only.
- No real orders.
- No real money.
- No historical trade backfill.
- No threshold tuning from already observed results.
- Data-quality and executable-liquidity checks stay fail-closed.
