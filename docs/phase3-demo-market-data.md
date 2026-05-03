# Phase 3: Demo Market Data Foundation

## Goal

Make the MVP runnable without external API keys by adding deterministic demo providers and first market-analysis API contracts.

## Included

- `MockMarketDataProvider` for the first MVP symbols: BTC, ETH, SOL, SPY, QQQ, NVDA, AAPL, XAU/USD, WTI, EUR/USD.
- `MockNewsProvider` and `MockMacroProvider` for daily brief context.
- `GET /brief` and `GET /api/v1/brief`.
- `GET /analyze/{symbol}` and `GET /api/v1/analyze/{symbol}`.
- Shared analytics disclaimer in all analysis responses.

## Done Criteria

- The product can return demo brief and symbol analysis responses without API keys.
- Unknown symbols return a structured 404 error.
- Tests cover provider contracts and API responses.
