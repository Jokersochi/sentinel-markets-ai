# Sentinel mobile API contract

Status: P0 contract baseline  
Canonical API prefix: `/api/v1`  
Issue: #3

## Contract goal

The mobile application is an untrusted presentation client. The Sentinel server is the only authority for market data, analysis, paper performance, watchlists, ledger history, audit evidence, and entitlements.

A `PLANNED` endpoint below is a contract target, not evidence that the backend feature already exists.

## Client trust model

### Mobile MAY

- authenticate a user/session against Sentinel;
- request server DTOs;
- cache server DTOs for offline display while retaining provenance and expiry metadata;
- format dates and numbers for presentation;
- sort/filter records already received from the server;
- render loading, unavailable, stale, offline and error states.

### Mobile MUST NOT

- call Gemini/OpenAI/CoinGecko/Finnhub/TwelveData/exchanges or another privileged market/AI provider directly;
- contain provider keys;
- synthesize a missing price, price change, analysis, signal, PnL, ROI, win rate, target, stop, audit event, watchlist ownership, or entitlement;
- reinterpret analytical stance into BUY/SELL advice;
- calculate canonical portfolio or strategy performance from partial local state;
- claim `live`, `real-time`, `verified`, or `audited` unless the server response explicitly supplies that status/provenance.

## Transport and authentication

- Production transport is HTTPS only.
- `/api/v1` is the canonical mobile path prefix.
- Root aliases currently exposed by the server are compatibility routes, not the mobile contract.
- The production base URL must point to a Sentinel-controlled API origin.
- `Authorization: Bearer <session-token>` is required for user-specific endpoints and is the target policy for production analytical endpoints.
- User-owned resources use the verified non-empty JWT `sub` as the ownership key; clients never send a `user_id` to select ownership.
- Correlation IDs should be preserved from response headers for support/debugging.
- Production logging must never record Authorization headers, cookies, provider credentials, private account bodies, or payment data.

## Provenance and freshness

A trusted financial DTO must expose enough metadata to answer:

- which mode produced it (`demo`, `paper`, or a separately reviewed future live-data mode);
- which source/provider produced its market datum;
- when Sentinel observed/calculated it;
- when it becomes stale;
- which server record/run identifies it when auditability matters.

Brief and analysis responses expose a `freshness` object with:

- `status`: `fixture`, `current`, or `stale`;
- `generated_at`: when Sentinel assembled the response;
- `observed_at`: when underlying market data was actually observed;
- `stale_after`: when a current observation becomes stale.

Static demo fixtures MUST use `status=fixture`, while `observed_at` and `stale_after` MUST be `null`. A current server timestamp must never be attached to fixture data in a way that makes the fixture look like a live observation. Schema validation rejects fixture metadata that claims observation/staleness timestamps.

Missing provenance is a product limitation that must be visible; it is never replaced by a plausible local fallback.

## Existing endpoints

### GET `/api/v1/brief`

Status: `AVAILABLE / FIXTURE-LABELLED / HARDENING REQUIRED`

Current response includes `mode`, `freshness`, summary, macro context, headlines, watchlist quotes, and a disclaimer.

Current demo semantics:

- `mode=demo`;
- `freshness.status=fixture`;
- `freshness.generated_at` records response assembly time only;
- `freshness.observed_at=null`;
- `freshness.stale_after=null`;
- nested demo sources remain labelled `mock`.

Mobile rules:

- display demo/fixture mode prominently;
- never present `generated_at` as the market-data observation time;
- preserve the server risk disclaimer;
- do not infer individual asset recommendations;
- no local fallback brief.

Remaining production hardening:

- authenticated production-mobile policy;
- provider-backed content and real observation/freshness timestamps for any surface labelled current.

### GET `/api/v1/analyze/{symbol}`

Status: `AVAILABLE / FIXTURE-LABELLED / HARDENING REQUIRED`

Current response includes `mode`, `freshness`, symbol, quote, analytical stance, risk score, confidence, factors, and disclaimer.

Current demo semantics:

- `mode=demo`;
- `freshness.status=fixture`;
- `freshness.generated_at` records response assembly time only;
- `freshness.observed_at=null`;
- `freshness.stale_after=null`;
- quote source remains `mock`.

Mobile rules:

- stance is analytical context, not a trade directive;
- never transform stance to BUY/SELL;
- never derive target/stop locally;
- never present fixture data as current because the response has a recent `generated_at`;
- never replace 404/503 or missing data with prototype fallback content.

Remaining production hardening:

- provider-backed factors with explicit current-data provenance;
- authenticated production-mobile policy.

### GET `/api/v1/price/{symbol}`

Status: `AVAILABLE / PROVENANCE-HARDENED`

Typed response:

- `symbol`;
- `price`;
- `change_percent_24h` — nullable when the provider does not supply it;
- `source`;
- `observed_at`;
- `stale_after`.

Current semantics:

- supported price symbol map is currently limited to BTC, ETH and SOL;
- missing USD price fails closed with HTTP 503;
- missing 24-hour change remains unknown (`null`) rather than being fabricated as `0.0`;
- provider failure is HTTP 503;
- clients must not substitute local prices on failure.

Remaining production hardening:

- production mobile authentication policy;
- explicit rate-limit policy;
- broader asset/provider coverage through the canonical server data layer rather than client providers.

### GET `/api/v1/paper/status`

Status: `AVAILABLE`

Purpose: server-authoritative paper strategy summary and ROI status.

Response includes `mode = "paper"`, `real_orders_enabled = false`, latest-run state, and per-strategy cash/equity/PnL/fees/open positions/return/drawdown.

Mobile rules:

- every strategy/performance surface must visibly say PAPER;
- `real_orders_enabled=false` is a server safety assertion and cannot be overridden by the client;
- ROI/return is historical paper performance, never expected or guaranteed return;
- missing latest run renders as unavailable;
- strategy state is read-only from mobile under this contract.

### GET `/api/v1/auth/me`

Status: `AVAILABLE`

Purpose: validate bearer session and return server token identity/role.

Mobile rules:

- use server validation to establish authenticated UI state;
- do not derive subscription/premium rights from persisted local booleans.

### GET `/api/v1/watchlist`

Status: `AVAILABLE / AUTHENTICATED`

Returns only assets owned by the verified JWT subject:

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

Ownership rules:

- bearer authentication is mandatory;
- token must contain a non-empty string `sub`;
- ownership is derived from that verified subject, never from a client-supplied user id;
- a subject can never list another subject's items.

### PUT `/api/v1/watchlist/{symbol}`

Status: `AVAILABLE / AUTHENTICATED`

Idempotently saves a normalized supported asset for the current subject. Repeating the same symbol does not create duplicates.

Current watchlist universe follows the canonical MVP analysis set: BTC, ETH, SOL, SPY, QQQ, NVDA, AAPL, XAU/USD, WTI, and EUR/USD.

### DELETE `/api/v1/watchlist/{symbol}`

Status: `AVAILABLE / AUTHENTICATED`

Idempotently removes only the current subject's matching item. A delete issued by one subject cannot remove another subject's item.

## Required endpoints — not implemented yet

### Analysis history

#### GET `/api/v1/analysis/history`

Status: `PLANNED`

Target fields per row:

- immutable server `id`;
- symbol;
- creation/observation time;
- mode;
- stance;
- risk score;
- confidence;
- provenance/source reference;
- disclaimer version.

The client may cache rows but may not create canonical history rows.

### Paper ledger

#### GET `/api/v1/paper/ledger`

Status: `PLANNED`

Target row fields include immutable trade id, strategy version, symbol, executed paper side where applicable, open/close time, entry/exit price, initial risk, realized PnL, R multiple, fees, exit reason, paper mode, and run/provenance id.

No row may be manufactured for visual fullness.

### Trust Ledger / audit events

#### GET `/api/v1/audit/events`

Status: `PLANNED`

Target event fields include event id/time/type, subject type/id, mode, summary, immutable evidence/reference metadata, and optional correlation/run id.

Failed, voided, blocked and rejected events remain visible when relevant to auditability.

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

The server decides entitlement. Android must not contain `isPremiumActive` or an equivalent authority flag except ephemeral rendering state derived from this response.

## Error behavior

The client must explicitly handle at least 400, 401, 403, 404, 409, 429, 503 and generic 5xx responses.

For every financial surface, errors fail closed. An error cannot trigger a demo fallback unless the user is explicitly inside a separately labelled demo fixture/build.

## Offline/cache behavior

Offline support is display-only. A cached financial record must retain server identity where applicable, source/provider label, server observation timestamp, mode, and freshness/expiry state.

Fixture responses may be cached only as explicitly labelled demo content. A recent `generated_at` does not make a fixture current.

Expired data may be shown only with an obvious STALE/OFFLINE treatment when product policy permits it. Stale data must never silently appear current.

A cached watchlist is never authoritative for ownership: it may render offline as a cache, but add/delete reconciliation must go through the authenticated server API.

## Security requirements

- no provider keys in Gradle properties compiled into the app;
- no privileged provider base URLs in production source;
- no BODY-level production logging;
- TLS/certificate errors fail closed;
- session tokens use Android secure-storage patterns;
- logout deletes local session material;
- fixture/debug builds are visually distinguishable;
- screenshots/crash logs do not expose tokens/payment data;
- server-side authorization and rate limiting remain authoritative.

## Implementation gates

### Gate 1 — baseline contract

- [x] Canonical `/api/v1` prefix selected.
- [x] Existing brief/analysis/price/paper/auth endpoints inventoried.
- [x] Watchlist/ledger/audit/entitlement target contracts defined.
- [x] Client fail-closed and no-fabrication policy defined.
- [x] File-level Android extraction map recorded.

### Gate 2 — server hardening

- [x] Add typed source/observation/freshness schema to `/price/{symbol}`.
- [x] Preserve missing price change as unknown instead of fabricating zero.
- [x] Add response-level freshness metadata to brief/analysis without mislabelling fixtures as current data.
- [x] Implement authenticated watchlist persistence with per-subject isolation.
- [ ] Implement read-only paper ledger.
- [ ] Implement audit event feed.
- [ ] Implement/normalize entitlements endpoint.
- [ ] Add contract/integration tests for all mobile-required APIs.

### Gate 3 — Android networking

Blocked until the Gate 2 endpoints required by the first migrated screens are merged.

The first Android network milestone may bind auth, brief, analysis, price, paper status, and watchlist. Ledger/audit/entitlement surfaces remain disabled or explicit placeholders until their canonical endpoints exist.

## Acceptance tests for the eventual Android client

1. Remove network access: no new analysis, price or ROI is generated locally.
2. Return HTTP 503 for price: render unavailable, not a fallback value.
3. Omit provider 24h change: render unknown, not 0%.
4. Return demo brief/analysis: render `fixture` prominently; do not treat `generated_at` as a market observation.
5. Expire auth: return to authenticated-required state; never use a local premium flag.
6. Use two authenticated subjects: neither may read or delete the other's watchlist.
7. Return an empty ledger: render an honest empty state.
8. Return paper status with `real_orders_enabled=false`: no UI control can override it.
9. Scan APK/source: no provider API key or privileged provider hostname.
10. Production logging: no request/response bodies or Authorization values.
11. Advance cached current quote beyond freshness: mark it stale or hide it according to policy.
