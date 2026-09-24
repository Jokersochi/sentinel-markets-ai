# Product analytics event taxonomy

Sentinel's server-side product telemetry is intentionally aggregate and privacy-preserving.
PostHog is disabled by default and events are emitted only when `POSTHOG_ENABLED=true`.

## Privacy boundary

The API uses an explicit per-event property allowlist. Undocumented properties are dropped before
they reach the PostHog client. Server events use the shared `sentinel-api` distinct ID and do not
export authenticated subjects or create PostHog person profiles.

Never add these fields to server product events:

- user IDs, JWT subjects, emails, names, phone numbers, IP addresses, GeoIP data;
- authorization headers, tokens, cookies, query strings, request or response bodies;
- portfolio balances, position sizes, order details, payment amounts or provider secrets;
- free-form prompts, news text, model chain-of-thought, exception locals or code variables.

If unique-user funnels are required later, add a separately reviewed anonymous-client identity
scheme rather than exporting the backend authentication subject.

## Canonical events

| Event | When emitted | Allowed properties | Purpose |
| --- | --- | --- | --- |
| `market_brief_viewed` | A brief is successfully built | `mode`, `data_status` | Brief usage and fixture/live migration |
| `asset_analysis_completed` | A symbol analysis completes | `asset_symbol`, `mode`, `stance`, `risk_band`, `confidence_band`, `data_status` | Core research usage and output mix |
| `price_observation_served` | A current price response is returned | `asset_symbol`, `provider`, `freshness_seconds` | Provider usage and freshness contract |
| `watchlist_item_added` | A new item is persisted | `asset_symbol`, `asset_type` | Watchlist adoption |
| `watchlist_item_removed` | A delete request completes | `asset_symbol`, `asset_type` | Watchlist churn signal |
| `payment_checkout_blocked` | An authenticated checkout attempt reaches the fail-closed payment endpoint | `plan_known` | Demand signal before verified payments launch |

## Initial dashboards

1. **Product usage:** brief views, completed analyses, watchlist adds/removes.
2. **AI output health:** analysis volume split by data status, confidence band, risk band and stance.
3. **Market-data health:** served observations by provider and freshness target.
4. **Revenue demand:** blocked checkout attempts split only by whether the requested plan is known.

These backend events are aggregate. Do not interpret them as unique users, conversion rate, retention
or revenue. Those metrics require a separately reviewed identity layer and verified payment events.

## Quality rule

PostHog measures product usage, not investment correctness. Forecast accuracy, calibration, Brier/ECE,
outcomes and postmortems belong in the Sentinel Trust Ledger/evaluation pipeline and should only be
joined into product reporting through reviewed aggregate metrics.
