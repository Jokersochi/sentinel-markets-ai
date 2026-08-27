# Sentinel Markets AI Mobile

Clean Android client baseline for the canonical `Jokersochi/sentinel-markets-ai` repository.

## Current milestone

This project intentionally renders a network-disconnected shell only.

- No `INTERNET` permission.
- No market-data, exchange, AI-provider, payment, or Supabase SDKs.
- No provider secrets or secrets Gradle plugin.
- No Room database and no local financial source of truth.
- No HTTP logging dependency.
- No local price, PnL, ROI, signal, target, stop, entitlement, or ledger generation.
- `ClientPolicy.realOrdersEnabled` is hard-coded to `false`.
- Financial panels show unavailable state until canonical Sentinel API networking is added.

The old `Jokersochi/Sentinel-Markets-AI-` repository is a visual reference only. See `../../docs/mobile/ANDROID_EXTRACTION_MAP.md` and `../../docs/mobile/MOBILE_API_CONTRACT.md` before moving any component into this project.

## Build

The CI baseline uses JDK 17, Gradle 9.3.1, Android Gradle Plugin 9.1.1, API 36 compile/target SDK, and the Compose BOM declared in `app/build.gradle.kts`.

From this directory, with the matching Gradle and Android SDK installed:

```bash
gradle :app:testDebugUnitTest :app:assembleDebug
```

## Next safe milestone

Add one Sentinel-owned HTTPS API client only after the networking PR also adds authentication/session handling, provenance/freshness DTOs, fail-closed error states, and tests proving that no local fallback financial data can appear.
