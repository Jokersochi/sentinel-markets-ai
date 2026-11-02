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

Brief and compatibility analysis responses expose a `freshness` object with:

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

Status: `AVAILABLE / FIXTURE-LABELLED / COMPATIBILITY`

This compatibility endpoint returns `mode`, `freshness`, symbol, quote, analytical stance, risk score, confidence, factors, and disclaimer, but it does not create the canonical persistent analysis record used for user history and Trust Ledger views.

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

New authenticated clients should use the persistent endpoint below whenever an analysis must appear in canonical history or the Trust Ledger.

### POST `/api/v1/analysis/{symbol}`

Status: `AVAILABLE / AUTHENTICATED / PERSISTED / FIXTURE-LABELLED`

Purpose: create or replay one server-authoritative analytical run and atomically persist its strict agent outputs, report and hash-chained pipeline audit trail.

Requirements and semantics:

- bearer authentication is mandatory;
- `Idempotency-Key` header is mandatory, 8-128 characters;
- the raw client idempotency key is not stored; the database key is a SHA-256 digest scoped to the verified JWT subject;
- the key is reserved before provider/model pipeline work, so concurrent duplicates cannot intentionally start a second canonical run;
- reusing the same key for the same request replays the existing terminal result;
- reusing the same key for a different symbol returns HTTP 409;
- path symbols containing `/`, including `XAU/USD` and `EUR/USD`, are supported;
- the current pipeline is still `mode=demo` with `data_status=fixture`; persistence does not upgrade fixture data to live/current data;
- a completed response contains stable `job_id`, `report_id`, `request_id`, `correlation_id` and the strict report;
- a compliance-blocked run exposes no report and keeps its audit trail.

Mobile must never fabricate a history row when this call fails.

### GET `/api/v1/analysis/history`

Status: `AVAILABLE / AUTHENTICATED`

Returns only completed reports owned by the verified JWT subject, newest first. Fields include:

- `report_id` and `job_id`;
- `request_id` and `correlation_id`;
- symbol, asset type and timeframe;
- mode and data status;
- stance, confidence and risk score;
- creation time and disclaimer.

Cursor pagination uses `before_id`; `limit` is bounded by the server. The client may cache rows for display but may not create or alter canonical history rows.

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

### GET `/api/v1/paper/ledger`

Status: `AVAILABLE / READ-ONLY`

Returns immutable server paper-ledger events with bounded cursor pagination (`limit`, `before_sequence`). The API reads the canonical ledger rather than reconstructing or inventing trading history.

Mobile rules:

- paper mode must remain visible;
- no row may be manufactured for visual fullness;
- event sequence, provenance and values are server authority;
- this endpoint does not enable real-order execution.

### GET `/api/v1/audit/events`

Status: `AVAILABLE / AUTHENTICATED / READ-ONLY`

Purpose: safe Trust Ledger projection for analysis pipeline audit events owned by the verified JWT subject.

Returned fields include audit id/time, canonical pipeline stage/status, payload digest, analysis-job object id, correlation id, previous hash and record hash. Raw pipeline payloads are not exposed by this endpoint.

Integrity rules:

- every returned job is cross-checked against its immutable `AnalysisJob` ownership/correlation metadata;
- Sentinel loads and verifies the complete four-stage pipeline chain even when only part of that chain falls inside the requested page;
- stage order and adjacent `previous_hash` continuity must be complete;
- new audit rows use `analysis-pipeline-hash-v2`, binding actor subject, action, object type/id, correlation id, timestamp, previous hash and payload into the record hash;
- legacy pre-v2 analysis audit rows remain readable only when their legacy hash and immutable job metadata both verify;
- missing, reordered, reassigned or hash-corrupted events fail closed rather than being presented as verified.

### GET `/api/v1/auth/me`

Status: `AVAILABLE`

Purpose: validate bearer session and return server token identity/role.

Mobile rules:

- use server validation to establish authenticated UI state;
- do not derive subscription/premium rights from persisted local booleans.

### GET `/api/v1/entitlements`

Status: `AVAILABLE / AUTHENTICATED`

The server derives the current subject's plan, status, features and expiry from the subscription domain. The client may render these values but never owns the entitlement decision.

Android must not contain `isPremiumActive` or an equivalent authority flag except ephemeral rendering state derived from this response.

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
- server-side authorization and rate limiting remain authoritative;
- clients never persist or log raw `Idempotency-Key` values as credentials or user identity;
- Trust Ledger verification remains server-side; the client renders returned verification metadata but cannot assert audit validity independently.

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
- [x] Implement idempotent persistent analysis execution and authenticated history.
- [x] Implement read-only paper ledger.
- [x] Implement authenticated Trust Ledger audit event feed with full-chain verification.
- [x] Implement/normalize entitlements endpoint.
- [x] Add contract/integration tests for the server APIs required by the first mobile networking milestone.

### Gate 3 — Android networking

Server Gate 2 is available for the first mobile networking milestone. Android may bind auth, brief, persistent analysis/history, price, paper status/ledger, watchlist, audit events and entitlements while preserving the untrusted-client boundary.

Provider-backed current analysis remains separate production hardening: fixture-labelled analytical responses must remain visibly demo until a reviewed server provider pipeline supplies current provenance.

## Acceptance tests for the eventual Android client

1. Remove network access: no new analysis, price or ROI is generated locally.
2. Return HTTP 503 for price: render unavailable, not a fallback value.
3. Omit provider 24h change: render unknown, not 0%.
4. Return demo brief/analysis: render `fixture` prominently; do not treat a recent timestamp as a market observation.
5. Expire auth: return to authenticated-required state; never use a local premium flag.
6. Use two authenticated subjects: neither may read the other's watchlist, analysis history or Trust Ledger events.
7. Return an empty paper ledger or audit feed: render an honest empty state.
8. Return paper status with `real_orders_enabled=false`: no UI control can override it.
9. Reuse one idempotency key for another symbol: render the server's 409 conflict and do not create a local replacement record.
10. Scan APK/source: no provider API key or privileged provider hostname.
11. Production logging: no request/response bodies, Authorization values or idempotency keys.
12. Advance cached current quote beyond freshness: mark it stale or hide it according to policy.
