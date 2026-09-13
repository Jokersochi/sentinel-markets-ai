# Legacy Android Client Reference

Source reviewed: `Jokersochi/Sentinel-Markets-AI-`.

The canonical product remains `Jokersochi/sentinel-markets-ai`. The legacy Android/Jetpack Compose AI Studio repository is not an authoritative market-data, signal, performance, or risk system.

## Reusable client patterns

### Terminal information architecture
The Android prototype organizes the product into a small set of mobile-first tabs:
- Terminal
- Brief
- Watchlist
- Ledger
- Premium

This is a reasonable reference for a future native client, but every screen must consume canonical authenticated APIs.

### Local cache / offline-friendly presentation
Room-based local persistence can be useful for:
- cached watchlist display;
- recently viewed reports;
- non-authoritative UI history;
- offline shell/loading behavior.

Local mobile storage must never become the source of truth for signal outcomes, subscriptions, risk policy, entitlements, or audited performance.

### Compose client architecture
Potentially reusable patterns:
- a ViewModel-owned UI state;
- `StateFlow` for screen data;
- explicit loading/success/error states;
- Compose UI tests / Robolectric / Roborazzi visual tests;
- a thin Retrofit client boundary.

### Trust Ledger presentation
The visual concept of a chronological ledger is worth keeping, but ledger entries must be downloaded from the canonical server with stable IDs, timestamps, provenance, resolution status and audit metadata.

## Explicitly rejected from migration

Do not migrate:
- pre-seeded hard-coded win/loss examples as if they were real trading history;
- simulated pending signals created for demo visibility;
- locally synthesized agent accuracy percentages;
- fallback text containing simulated current market facts;
- direct authority for market analysis inside the mobile client;
- direct privileged Gemini/data-provider credentials inside the APK;
- local premium/white-label booleans as authorization or billing truth;
- duplicated signal-quality/risk formulas that can drift from canonical server logic.

## Future native-client contract

If a native Android client is built later:

1. authenticate against the canonical service;
2. fetch briefs, analyses, watchlists, reports and ledger entries from canonical APIs;
3. keep market-data provenance/freshness visible;
4. keep entitlement checks server-authoritative;
5. treat Room as cache only;
6. perform no privileged provider calls directly from the device;
7. use explicit offline/stale states;
8. reuse the canonical risk/compliance/audit semantics rather than reproducing them locally.

## Extraction decision

The worthwhile architectural/UI ideas from `Sentinel-Markets-AI-` are documented above. The demo performance history, simulated metrics and local authority model are explicitly rejected.

There is no need to preserve the legacy Android repository as a second active Sentinel implementation. A future Android client should start from the canonical API contracts and may use this document as the product/UX reference.

Subject to final deployment/distribution checks, `Jokersochi/Sentinel-Markets-AI-` is deletion/archive-ready.
