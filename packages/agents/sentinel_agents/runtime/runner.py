from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sentinel_agents.lab import (
    Action,
    MarketFeatures,
    MarketQuote,
    Regime,
    PaperTradingEngine,
    SPECS,
    StrategyDecision,
    StrategyRegistry,
)
from sentinel_agents.lab.ledger import SQLiteLedger
from sentinel_agents.lab.models import utc_now

from .features import FeatureBuilder
from .market_data import MarketDataGateway
from .models import MarketObservation, RuntimeInstrument, RuntimeRunSummary
from .store import RuntimeStore


@dataclass(slots=True)
class PaperRuntime:
    ledger: SQLiteLedger
    store: RuntimeStore
    gateway: MarketDataGateway
    instruments: tuple[RuntimeInstrument, ...]
    feature_builder: FeatureBuilder = FeatureBuilder()

    async def run_once(self, *, now: datetime | None = None) -> RuntimeRunSummary:
        started_at = now or utc_now()
        batch = await self.gateway.fetch(self.instruments, now=started_at)
        self.store.save_observations(batch.observations)

        histories = {
            instrument.symbol: self.store.load_history(instrument.symbol, limit=72)
            for instrument in self.instruments
        }
        features = {
            symbol: self.feature_builder.build(symbol, history)
            for symbol, history in histories.items()
            if history
        }
        engine = PaperTradingEngine(self.ledger)
        accounts = {version: engine.load_or_create_account(version) for version in SPECS}

        for account in accounts.values():
            engine.process_stops(account=account, quotes=batch.quotes, now=started_at)

        eligible_quotes = self._eligible_quotes(engine, batch.quotes, started_at)
        eligible_features = {
            symbol: feature for symbol, feature in features.items() if symbol in eligible_quotes
        }
        decisions = self._decisions(eligible_features, eligible_quotes, histories, started_at)
        execution_errors = dict(batch.errors)

        for version, decision in decisions.items():
            account = accounts[version]
            if decision.action is not Action.OPEN or account.positions:
                continue
            try:
                if version == "v2.6":
                    if decision.symbol is None or decision.pair_symbol is None:
                        raise ValueError("pair decision is incomplete")
                    engine.execute_pair_open(
                        account=account,
                        decision=decision,
                        first_quote=eligible_quotes[decision.symbol],
                        second_quote=eligible_quotes[decision.pair_symbol],
                        now=started_at,
                    )
                else:
                    if decision.symbol is None:
                        raise ValueError("open decision is missing symbol")
                    engine.execute_open(
                        account=account,
                        decision=decision,
                        quote=eligible_quotes[decision.symbol],
                        now=started_at,
                    )
            except (KeyError, ValueError) as exc:
                execution_errors[version] = str(exc)
                self.ledger.append(
                    timestamp=started_at,
                    version=version,
                    event_type="EXECUTION_REJECTED",
                    payload={"reason": str(exc), "decision": decision.reason},
                )

        for account in accounts.values():
            account.peak_equity = max(account.peak_equity, account.equity(batch.quotes))
        engine.checkpoint(accounts, started_at)

        finished_at = utc_now() if now is None else started_at
        status = "ok" if not execution_errors else "degraded"
        if not batch.quotes:
            status = "failed"
        summary = RuntimeRunSummary(
            started_at=started_at,
            finished_at=finished_at,
            status=status,
            universe_size=len(self.instruments),
            tradable_quotes=len(eligible_quotes),
            decisions={version: decision.reason for version, decision in decisions.items()},
            errors=execution_errors,
        )
        self.store.record_run(summary)
        return summary

    @staticmethod
    def _eligible_quotes(
        engine: PaperTradingEngine, quotes: dict[str, MarketQuote], now: datetime
    ) -> dict[str, MarketQuote]:
        eligible: dict[str, MarketQuote] = {}
        for symbol, quote in quotes.items():
            result = engine.quality_policy.check_new_entry(quote, now)
            if result.tradable:
                eligible[symbol] = quote
        return eligible

    def _decisions(
        self,
        features: dict[str, MarketFeatures],
        quotes: dict[str, MarketQuote],
        histories: dict[str, list[MarketObservation]],
        now: datetime,
    ) -> dict[str, StrategyDecision]:
        values = list(features.values())
        control = [item for item in values if item.symbol in {"BTC/USD", "ETH/USD"}]
        btc = features.get("BTC/USD")
        eth = features.get("ETH/USD")
        pair_first = None
        if btc is not None and eth is not None:
            pair_first = self.feature_builder.build_pair(
                btc,
                histories.get("BTC/USD", []),
                histories.get("ETH/USD", []),
            )
        return {
            "v2": StrategyRegistry.control(_best(control, "score")),
            "v2.1": StrategyRegistry.balanced(_best(values, "score")),
            "v2.2": StrategyRegistry.trend(_best(values, "trend_score")),
            "v2.3": StrategyRegistry.range(_best(values, "mean_reversion_score")),
            "v2.4": StrategyRegistry.relative_strength(values),
            "v2.5": StrategyRegistry.vol_adaptive(_best(values, "score")),
            "v2.6": (
                StrategyRegistry.pairs(pair_first, eth)
                if pair_first is not None and eth is not None
                else StrategyDecision("v2.6", Action.HOLD, reason="pair_data_unavailable")
            ),
            "v2.7": StrategyRegistry.random_control(now=now, eligible_quotes=quotes),
            "v2.8": StrategyRegistry.global_rotation(values),
        }


def _best(features: list[MarketFeatures], attribute: str) -> MarketFeatures:
    if not features:
        return MarketFeatures(symbol="UNAVAILABLE", regime=Regime.MIXED)
    return max(features, key=lambda item: abs(float(getattr(item, attribute))))
