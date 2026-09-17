# Continuous PAPER Trading KPI

Target operating mode for Sentinel Markets AI research only.

- PAPER-only. Real orders and live-money execution remain disabled.
- 24/7 market-data coverage is required for crypto symbols.
- Equity/ETF strategies remain market-hours aware.
- $500/day is a research KPI, not a guaranteed return.
- No backfill and no synthetic fills.
- Quality, freshness, liquidity, spread, slippage, fee, drawdown, and stop gates remain mandatory.
- If valid data or executable liquidity is unavailable, the correct action is NO_TRADE.
- KPI tracking must separate gross P/L, net P/L after costs, realized P/L, unrealized P/L, fees, drawdown, turnover, and number of closed trades.
- No parameter changes during an active forward-evaluation window unless the experiment is explicitly restarted and versioned.
