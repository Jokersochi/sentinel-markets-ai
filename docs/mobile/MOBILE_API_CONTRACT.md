# Sentinel mobile API contract

Status: P0 contract baseline  
Canonical API prefix: `/api/v1`  
Issue: #3

## Contract goal

The mobile application is an untrusted presentation client. The Sentinel server is the only authority for market data, analysis, paper performance, ledger history, audit evidence, and entitlements.

This document separates endpoints that already exist from endpoints that are required before the corresponding Android screen can become production-capable. A `PLANNED` endpoint is not evidence that a backend feature exists.

## Client trust model

### The mobile client MAY

- authenticate a user/session against Sentinel;
- request server DTOs;
- cache server DTOs for offline display with their original provenance and expiry metadata;
- format numbers/dates for presentation;
- sort/filter already received records;
- render loading, unavailable, stale and error states.

### The mobile client MUST NOT

- call Gemini/OpenAI/CoinGecko/Finnhub/TwelveData/exchanges or any privileged market/AI provider directly;
- contain provider keys;
- synthesize a missing price, analysis, signal, PnL, ROI, win rate, target, stop, audit event, or entitlement;
- reinterpret analytical stance into BUY/SELL advice;
- calculate canonical portfolio or strategy performance from partial local state;
- claim "live", "real-time", "verified", or "audited" unless the server response explicitly supplies the corresponding status/provenance.

## Transport

- Production transport: HTTPS only.
- Canonical path prefix: `/api/v1`.
- Root aliases currently exposed by the server are compatibility routes, not the mobile contract.
- Production client base URL must point to the Sentinel-controlled API origin.
- `Authorization: Bearer <session-token>` is required for user-specific endpoints and is the target policy for production mobile analytical endpoints.
- Correlation IDs should be preserved from server response headers for support/debugging.
- Production logging must never record Authorization headers, cookies, provider credentials, full response bodies containing private account data, or payment data.

## Common provenance envelope requirements

Before a datum is trusted by a production mobile financial surface, its server DTO should expose enough metadata to answer:

- What mode produced it? (`demo`, `paper`, or an explicitly future-reviewed live-data mode.)
- Which source/provider produced the underlying market datum?
- When was it observed/calculated (`as_of`)?
- Is it stale or what is its freshness window (`stale_after` or equivalent)?
- What server record/run identifies it when auditability matters?

Where an existing endpoint does not yet expose this metadata, that gap is recorded below and the Android production binding remains blocked or must visibly label the response according to its current mode.

## Existing endpoints

### GET `/api/v1/brief`

Status: `AVAILABLE / HARDENING REQUIRED`

Purpose: render the daily market brief.

Current response shape:

- `mode`
- `summary`
- `macro`
  - `dxy`
  - `us10y`
  - `vix`
  - `source`
- `headlines[]`
  - `title`
  - `source`
  - `url`
- `watchlist[]`
  - `symbol`
  - `price`
  - `source`
  - `change_percent_24h`
- `disclaimer`

Mobile rules:

- render `mode` prominently when it is demo/paper;
- render the server disclaimer unchanged or with only presentation formatting;
- do not infer individual asset recommendations from the summary;
- no local fallback brief.

Required hardening before final production binding:

- add response-level `as_of`;
- add explicit freshness semantics;
- require/define production mobile authentication policy;
- ensure provider-backed rather than demo/mock content for any surface labelled current.

### GET `/api/v1/analyze/{symbol}`

Status: `AVAILABLE / HARDENING REQUIRED`

Purpose: render server analysis for one symbol.

Current response shape:

- `mode`
- `symbol`
- `quote`
  - `symbol`
  - `price`
  - `source`
  - `change_percent_24h`
- `stance` (`constructive`, `neutral`, `cautious`)
- `risk_score` (0-100)
- `confidence` (0.0-1.0)
- `factors[]`
- `disclaimer`

Mobile rules:

- `stance` is analytical context, not a trade directive;
- never transform stance to BUY/SELL;
- never derive a target or stop locally;
- never replace an error/404/503 with prototype fallback content.

Required hardening:

- add `as_of` and freshness metadata;
- define provider provenance for every factor that depends on current market data;
- bind to authenticated mobile sessions for production use.

### GET `/api/v1/price/{symbol}`

Status: `AVAILABLE / NOT YET MOBILE-PRODUCTION SAFE`

Current response:

- `symbol`
- `price`
- `change_24h`

Current known limitations:

- endpoint currently supports a limited crypto symbol map;
- response lacks typed schema provenance fields such as `source` and `as_of`;
- provider failure correctly becomes HTTP 503; the client must preserve that failure rather than fabricate a price.

Required before production Android price display:

- typed response schema;
- `source`;
- `as_of`;
- explicit freshness/staleness policy;
- authentication/rate-limit policy appropriate for the mobile client.

### GET `/api/v1/paper/status`

Status: `AVAILABLE`

Purpose: server-authoritative paper strategy summary / ROI status.

Response:

- `mode = "paper"`
- `real_orders_enabled = false`
- `latest_run`
  - `started_at`
  - `finished_at`
  - `status`
  - `universe_size`
  - `tradable_quotes`
  - `errors`
- `strategies[]`
  - `version`
  - `updated_at`
  - `cash`
  - `equity`
  - `realized_pnl`
  - `fees`
  - `open_positions`
  - `return_pct`
  - `drawdown_pct`

Mobile rules:

- every strategy surface must visibly say PAPER;
- `real_orders_enabled=false` is a safety assertion, not a toggle controlled by the client;
- ROI/return must be rendered exactly as server paper performance, never as expected or guaranteed return;
- if `latest_run` is missing, show no run data rather than inventing last-updated time;
- strategy state is read-only from mobile under this contract.

### GET `/api/v1/auth/me`

Status: `AVAILABLE`

Purpose: validate bearer session and return server user identity/role.

Mobile rules:

- use server validation to establish authenticated UI state;
- do not derive subscription/premium rights from locally persisted booleans.

## Required endpoints — not implemented yet

These endpoint names define the target mobile contract. They must not be used by production Android code until implemented, tested and merged.

### Watchlist

#### GET `/api/v1/watchlist`

Status: `PLANNED`

Target response:

```json
{
  "items": [
    {
      "symbol": "BTC",
      "asset_type": "crypto",
      "added_at": "2026-08-17T00:00:00Z"
    }
  ],
  "as_of": "2026-08-17T00:00:00Z"
}
```

#### PUT `/api/v1/watchlist/{symbol}`

Status: `PLANNED`

Semantics: idempotently add a normalized supported asset for the authenticated user.

#### DELETE `/api/v1/watchlist/{symbol}`

Status: `PLANNED`

Semantics: remove the symbol for the authenticated user.

Requirements:

- bearer authentication;
- server-side ownership;
- asset normalization/validation;
- no local default watchlist presented as the user's saved state.

### Analysis history

#### GET `/api/v1/analysis/history`

Status: `PLANNED`

Target fields per row:

- immutable server `id`;
- `symbol`;
- `created_at` / `as_of`;
- `mode`;
- `stance`;
- `risk_score`;
- `confidence`;
- `source_summary` or provenance reference;
- `disclaimer_version`;

The client may cache rows but may not create canonical history rows itself.

### Paper ledger

#### GET `/api/v1/paper/ledger`

Status: `PLANNED`

Purpose: read-only server evidence for paper positions/trades/outcomes.

Target row fields:

- immutable `trade_id`;
- `strategy_version`;
- `symbol`;
- `side` only when it represents an executed paper strategy action rather than advice;
- `opened_at`;
- `closed_at`;
- `entry_price`;
- `exit_price`;
- `initial_risk`;
- `realized_pnl`;
- `r_multiple`;
- `fees`;
- `exit_reason`;
- `mode = "paper"`;
- provenance/run id.

No row may be manufactured for visual fullness.

### Trust Ledger / audit events

#### GET `/api/v1/audit/events`

Status: `PLANNED`

Target event fields:

- `event_id`;
- `occurred_at`;
- `event_type`;
- `subject_type`;
- `subject_id`;
- `mode`;
- `summary`;
- immutable evidence/reference metadata;
- optional correlation/run id.

The endpoint is evidence-oriented, not a marketing feed. Failed/voided/blocked events must remain visible when relevant to auditability.

### Entitlements

#### GET `/api/v1/entitlements`

Status: `PLANNED / MAY WRAP EXISTING SUBSCRIPTION DOMAIN`

Target response:

```json
{
  "plan": "free",
  "features": ["brief", "analysis"],
  "status": "active",
  "expires_at": null,
  "as_of": "2026-08-17T00:00:00Z"
}
```

The server decides entitlement. Android must not contain `isPremiumActive` or equivalent authority flags except ephemeral rendering state derived from this response.

## Error behavior

The mobile client must handle at least:

- `400` invalid request;
- `401` missing/expired authentication;
- `403` insufficient entitlement/role;
- `404` unknown asset/resource;
- `409` state conflict where relevant;
- `429` rate limited;
- `503` upstream/provider/service unavailable;
- generic 5xx server failure.

For all of these, the financial display fails closed. An error cannot trigger demo fallback unless the user is explicitly inside a separately labelled demo fixture/build.

## Offline/cache behavior

Offline support is display-only.

A cached financial record must retain:

- server record identity where applicable;
- source/provider label;
- server `as_of` timestamp;
- mode;
- freshness/expiry state.

When expired, the client may display the cached value only with an obvious STALE/OFFLINE label if product policy allows it. It must never silently present stale data as current.

## Security requirements

- no provider keys in Gradle properties compiled into the app;
- no privileged provider base URLs in production source;
- no BODY-level production logging;
- certificate/TLS errors fail closed;
- auth/session tokens stored using Android secure storage patterns;
- logout deletes local session material;
- debug builds must be visually distinguishable when they use fixtures;
- screenshots/crash logs should not expose tokens or payment data;
- server-side rate limiting remains authoritative.

## Contract implementation gates

### Gate 1 — baseline contract

- [x] Canonical `/api/v1` prefix selected.
- [x] Existing brief/analysis/price/paper/auth endpoints inventoried.
- [x] Watchlist/ledger/audit/entitlement target contracts defined.
- [x] Client fail-closed and no-fabrication policy defined.

### Gate 2 — server hardening

- [ ] Add source/as-of/freshness schema to price/current-data endpoints.
- [ ] Implement authenticated watchlist persistence.
- [ ] Implement read-only paper ledger.
- [ ] Implement audit event feed.
- [ ] Implement/normalize entitlements endpoint.
- [ ] Add contract/integration tests for all mobile-required APIs.

### Gate 3 — Android networking

Blocked until Gate 2 endpoints required by the first migrated screens are merged.

The first Android network milestone should bind only to brief, analysis, auth and paper status. Watchlist/ledger screens remain disabled or explicit placeholders until their server endpoints exist.

## Acceptance tests for the eventual Android client

1. Remove network access: no new analysis/price/ROI is generated locally.
2. Return HTTP 503 for price: UI renders unavailable, not a fallback value.
3. Expire auth: UI returns to authenticated-required state; it does not use a local premium flag.
4. Return an empty ledger: UI renders an honest empty state.
5. Return paper status with `real_orders_enabled=false`: no UI control can override it.
6. Scan APK/source: no provider API key or privileged provider hostname.
7. Production logging: no request/response bodies or Authorization values.
8. Cache a quote, advance beyond freshness window: UI marks it stale or hides it according to policy.
