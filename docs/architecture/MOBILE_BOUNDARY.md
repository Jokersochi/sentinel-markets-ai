# Sentinel Markets AI — Mobile Security Boundary

## Trust model

Android, iOS and other mobile clients are untrusted clients of the Sentinel server API.

The mobile application is a presentation and interaction layer. It is not an execution engine, a market-data authority, a portfolio ledger, or a secret store.

## Secrets

Production mobile source must never contain:

- market-data provider API keys;
- broker/exchange API keys or secrets;
- OpenAI/LLM provider keys;
- payment secret keys;
- database credentials/service-role keys;
- server signing/JWT secrets;
- long-lived privileged bearer tokens.

A public Sentinel server base URL is not a secret. Authentication credentials issued to the signed-in end user may be handled through platform-secure storage, but service/provider secrets remain server-side.

## Network boundary

Mobile production code must call the Sentinel API for privileged or authoritative data.

It must not embed privileged direct integrations with providers such as CoinGecko, Finnhub, Twelve Data, exchanges, brokers, databases or LLM providers.

Public third-party content may only be added intentionally after a separate review; the default architecture is server-mediated.

## Logging

Production HTTP BODY logging is forbidden because request/response bodies can include access tokens, personal information, portfolio data or provider payloads.

Debug-only network logging must be explicitly scoped to debug builds and must still avoid secret values.

## Market truth and simulations

A client may contain sample/demo fixtures only when they are visibly and structurally separated from production data.

Production source must not generate a fake or simulated price/PnL and present it as live Sentinel state. Authoritative market price, portfolio value, paper PnL, risk state and order state come from the server.

## Execution

The current product phase is paper-only. A mobile client cannot enable real execution by bypassing or reimplementing server controls.

No client-side switch, hidden API key, locally generated order state or alternate provider path may turn the paper application into live trading.

## Repository policy

The canonical repository may remain server-only. If mobile source is added, CI scans mobile production source for the highest-risk boundary violations.

The scan intentionally ignores test/demo source directories so explicitly labelled fixtures can be tested without weakening the production boundary.
