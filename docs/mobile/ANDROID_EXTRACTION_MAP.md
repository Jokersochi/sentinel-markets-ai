# Android extraction map

Status: P0 migration source map  
Canonical repository: `Jokersochi/sentinel-markets-ai`  
Reference-only source repository: `Jokersochi/Sentinel-Markets-AI-`  
Issue: #3

## Purpose

The old Android/AI Studio repository is a visual and interaction reference only. It is not a trusted market-data, AI, signal, entitlement, portfolio, or trading source.

Nothing in the Android application may become authoritative for price, PnL, signal outcome, strategy performance, risk state, subscription state, or AI analysis. Those values must originate from the canonical Sentinel server, be timestamped, and carry an explicit mode/source label.

## Non-negotiable migration rules

1. Never copy a provider API key, provider hostname, or provider SDK call into a production mobile source set.
2. Never generate a market price, PnL, signal result, win rate, confidence score, or performance statistic locally as a fallback.
3. Missing or stale server data renders as unavailable/stale; it is never replaced by plausible-looking sample data.
4. Mobile production traffic goes only to the Sentinel API origin over HTTPS.
5. Authentication tokens are user/session credentials only; provider/service credentials stay server-side.
6. HTTP BODY logging is forbidden in production source. Debug logging must redact `Authorization`, cookies, query secrets, and response bodies containing user or market-account data.
7. `BUY`/`SELL` labels from the old prototype are not migrated as recommendations. The production client renders analytical stance, paper-only strategy state, and risk disclosure from the server.
8. `real_orders_enabled=false` remains a hard mobile assumption until a separate reviewed live-execution program changes the canonical server policy.

## File-level extraction matrix

| Source file | Classification | Action | Canonical destination / replacement | Reason |
|---|---|---|---|---|
| `app/src/main/java/com/example/ui/TerminalScreen.kt` | MIXED | Extract visual components only | Future `apps/mobile` Compose UI | Contains valuable terminal layout/motion but is tightly coupled to local fabricated state. |
| `app/src/main/java/com/example/ui/theme/Theme.kt` | KEEP-UI | Reuse/adapt | Future `apps/mobile/.../theme/Theme.kt` | Presentation only. |
| `app/src/main/java/com/example/ui/theme/Color.kt` | KEEP-UI | Reuse/adapt | Future mobile design tokens | Presentation only. |
| `app/src/main/java/com/example/ui/theme/Type.kt` | KEEP-UI | Reuse/adapt | Future mobile typography | Presentation only. |
| `app/src/main/res/drawable/*` | REVIEW-UI | Reuse only non-misleading assets | Future mobile resources | Icons/art can survive if labels do not imply live verification or profitability. |
| `app/src/main/java/com/example/ui/SentinelViewModel.kt` | REWRITE | Do not copy implementation | Server-backed mobile state layer | Seeds fake history, invokes client AI, synthesizes targets/stops and local briefs/performance. |
| `app/src/main/java/com/example/data/api/GeminiService.kt` | DELETE | Never migrate | Sentinel server APIs | Direct provider call, provider key in client path, BODY logging, fabricated fallback report/prices. |
| `app/src/main/java/com/example/data/database/Database.kt` | REWRITE | Do not migrate as source of truth | Server persistence + optional read-through mobile cache | Local Room entities store watchlist, reports and signal outcomes as authoritative state. |
| Gradle `GEMINI_API_KEY` / `BuildConfig.GEMINI_API_KEY` wiring | DELETE | Remove from production client | Server secret store | Provider secrets must never ship in APK/AAB. |
| Prototype local premium/white-label flags | DELETE | Do not migrate | Authenticated server entitlement endpoint | Client-side entitlement is forgeable. |
| Prototype seeded signal history | DELETE | Do not migrate | Server paper ledger/audit API | Historical wins/losses are fabricated demo content. |
| Prototype `calculateSimTarget` / `calculateSimStop` | DELETE | Do not migrate | Server analytical/risk response only when source-backed | Locally synthesised trade parameters can be mistaken for verified recommendations. |
| Prototype local daily/weekly brief generators | DELETE | Do not migrate | Server `/api/v1/brief` and future audited reports API | Fabricated macro/performance text is not acceptable in production. |

## Reusable UI inventory

The following concepts may be extracted after decoupling them from `SentinelViewModel` data:

- terminal scaffold and tab navigation;
- terminal header and mode badge;
- background grid treatment;
- `SkewedGeometricShape`;
- `SkewedContainer` and its press/entrance motion;
- tooltip container and geometric icon treatments;
- loading, empty, stale and error visual states;
- analysis cards as pure render functions receiving immutable server DTOs;
- watchlist rows as pure render functions;
- paper-ledger rows as pure render functions;
- risk/disclaimer surfaces;
- responsive spacing, typography and Material 3 theme tokens.

### UI extraction constraint

A reusable composable must accept data as parameters or a mobile-domain UI model. It must not import:

- `BuildConfig` secrets;
- Retrofit interfaces for third-party providers;
- Room entities that claim analytical truth;
- random/sample/fallback price generators;
- local PnL/win-rate calculators;
- paper execution logic.

## Unsafe source behavior confirmed

### `GeminiService.kt`

Do not copy any of the following behavior:

- `BuildConfig.GEMINI_API_KEY`;
- direct `generativelanguage.googleapis.com` traffic;
- `HttpLoggingInterceptor.Level.BODY`;
- prompt-based simulation of agent outputs;
- `generateFallbackReport()`;
- hard-coded BTC/ETH/SOL/SPY/QQQ/AAPL/NVDA/etc. prices;
- locally chosen bullish/bearish/neutral verdicts and confidence;
- locally generated risk/rating values.

### `SentinelViewModel.kt`

Do not copy any of the following behavior:

- pre-seeded WIN/LOSS signal records;
- locally generated `BUY`/`SELL` signal rows;
- synthetic target/stop calculations;
- `actualPnL = "ACTIVE"` placeholders presented as ledger state;
- local "real-time accuracy" wording;
- local daily brief fallback;
- local weekly model-accuracy calculations;
- local premium/white-label authority.

### `Database.kt`

Room may later be used only as a cache. It must not be the authority for:

- analysis history;
- signal/trade outcomes;
- paper performance;
- subscription/entitlement;
- audit events.

Every cached record that can influence a financial display must retain server identity/provenance fields such as `server_id`, `as_of`, `source`, `mode`, and cache expiry.

## Server-source mapping

| Mobile surface | Canonical source today | Migration status |
|---|---|---|
| Daily brief | `GET /api/v1/brief` | AVAILABLE; production provenance/staleness hardening still required. |
| Symbol analysis | `GET /api/v1/analyze/{symbol}` | AVAILABLE; canonical stance is `constructive/neutral/cautious`, not BUY/SELL. |
| Price | `GET /api/v1/price/{symbol}` | AVAILABLE for current supported crypto symbols; must add source/as-of schema before production mobile use. |
| Paper strategy status / ROI | `GET /api/v1/paper/status` | AVAILABLE; explicitly paper-only with `real_orders_enabled=false`. |
| User watchlist | No canonical persistence endpoint yet | BLOCKED; server model/API required before mobile sync. |
| Analysis history | No canonical user history endpoint yet | BLOCKED. |
| Paper ledger / closed trades | No public canonical ledger endpoint yet | BLOCKED; expose read-only server ledger, never recreate locally. |
| Audit events / Trust Ledger | No public canonical audit endpoint yet | BLOCKED. |
| Entitlements | Existing auth/subscription server modules | REVIEW before mobile binding; client flags are forbidden. |

## Extraction sequence

### Gate A — completed prerequisites

- Canonical repository chosen.
- Server-side paper-only architecture documented.
- CI client security boundary merged.
- Direct provider hosts/client secrets/BODY logging/fake production values are rejected by the canonical boundary scanner.

### Gate B — contract before app

1. Freeze `/api/v1` as the canonical mobile API prefix.
2. Add source timestamp/staleness semantics to market DTOs.
3. Define authenticated watchlist persistence.
4. Define read-only paper ledger and audit-event endpoints.
5. Define server entitlement response.
6. Add API contract tests.

No Android production networking work starts before Gate B is merged.

### Gate C — clean mobile shell

Create `apps/mobile` from a fresh Android project rather than copying the prototype wholesale. Import theme/resources/pure composables selectively. Add one Sentinel API client and auth/session storage. No third-party market/AI provider dependency is allowed.

### Gate D — screen-by-screen migration

Recommended order:

1. shell/header/navigation;
2. brief read-only screen;
3. symbol analysis read-only screen;
4. paper status/ROI screen;
5. watchlist after server persistence exists;
6. paper ledger and Trust Ledger after canonical APIs exist;
7. entitlement UI after server authority is verified.

## Archive policy for `Sentinel-Markets-AI-`

Do not delete the old repository during migration. After the clean mobile client covers the reusable UX:

1. tag the old repository with a final recovery tag;
2. link this extraction map from its README/archive notice;
3. mark it read-only/archive in GitHub;
4. retain commit history as recovery evidence;
5. do not deploy or distribute APK/AAB artifacts built from it.

## Definition of done

The extraction is complete only when:

- no mobile production code references provider keys or privileged provider hosts;
- all financial/AI displays come from Sentinel server DTOs;
- every displayed market/performance datum is timestamped and labelled by source/mode;
- unavailable data is visibly unavailable;
- paper performance is clearly labelled paper/simulated execution;
- mobile can never place real orders under the current canonical policy;
- the old Android repo is archived only after a recovery tag and mapping exist.
