from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from sentinel_agents.lab import (
    SPECS,
    Action,
    MarketFeatures,
    MarketQuote,
    PaperAccount,
    PaperTradingEngine,
    Regime,
    StrategyDecision,
    StrategyRegistry,
)
from sentinel_agents.lab.ledger import SQLiteLedger
from sentinel_agents.lab.models import utc_now
from sentinel_agents.lab.reentry_cooldown import active_v35_cooldown

from .exits import should_exit_position
from .features import FeatureBuilder
from .market_data import DEFAULT_UNIVERSE, V29_CRYPTO_SYMBOLS, MarketDataGateway
from .models import MarketObservation, RuntimeInstrument, RuntimeRunSummary
from .research_strategies import ResearchStrategyRegistry
from .store import RuntimeStore
from .trailing import trailing_stop_adjustment
from .v28 import V28_MAX_POSITIONS, next_global_rotation_decision
from .v29 import V29_MAX_POSITIONS
from .v310 import next_forward_cost_guard_decision
from .v311 import MAX_POSITIONS as V311_MAX_POSITIONS
from .v311 import next_liquidity_probe_decision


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
        execution_errors = dict(batch.errors)
        closed_versions: set[str] = set()
        blocked_versions: set[str] = set()
        lifecycle_reasons: dict[str, str] = {}
        protection_reasons: dict[str, str] = {}
        cooldown_reasons: dict[str, str] = {}

        for version, account in accounts.items():
            current_equity = account.equity(batch.quotes)
            protection = engine.risk_engine.evaluate_protection(
                account=account,
                current_equity=current_equity,
                limits=SPECS[version].limits,
                now=started_at,
            )
            if protection.changed:
                event_type = (
                    "RISK_PROTECTION_TRIGGERED"
                    if protection.state is not None
                    else "RISK_PROTECTION_RESET"
                )
                self.ledger.append(
                    timestamp=started_at,
                    version=version,
                    event_type=event_type,
                    payload={
                        "state": protection.state,
                        "equity": current_equity,
                        "day_start_equity": account.day_start_equity,
                        "week_start_equity": account.week_start_equity,
                        "peak_equity": account.peak_equity,
                    },
                )
            if protection.state is None:
                continue
            blocked_versions.add(version)
            protection_reasons[version] = protection.state
            if not account.positions:
                continue
            try:
                closed = self._close_for_protection(
                    engine=engine,
                    account=account,
                    quotes=batch.quotes,
                    now=started_at,
                    reason=protection.state,
                )
            except (KeyError, ValueError) as exc:
                execution_errors[f"{version}:protection"] = str(exc)
                self.ledger.append(
                    timestamp=started_at,
                    version=version,
                    event_type="EXECUTION_REJECTED",
                    payload={"reason": str(exc), "decision": protection.state},
                )
            else:
                if closed:
                    closed_versions.add(version)
                    lifecycle_reasons[version] = f"risk_{protection.state}"

        for version, account in accounts.items():
            if version in blocked_versions:
                continue
            try:
                stopped = engine.process_stops(
                    account=account,
                    quotes=batch.quotes,
                    now=started_at,
                )
            except (KeyError, ValueError) as exc:
                execution_errors[f"{version}:stop"] = str(exc)
                self.ledger.append(
                    timestamp=started_at,
                    version=version,
                    event_type="EXECUTION_REJECTED",
                    payload={"reason": str(exc), "decision": "stop_processing"},
                )
                continue
            if stopped:
                closed_versions.add(version)
                lifecycle_reasons[version] = "stop_breached"

        for version, account in accounts.items():
            if version in blocked_versions or version in closed_versions:
                continue
            for symbol, position in list(account.positions.items()):
                quote = batch.quotes.get(symbol)
                if quote is None:
                    continue
                adjustment = trailing_stop_adjustment(
                    account=account,
                    position=position,
                    quote=quote,
                    feature=features.get(symbol),
                )
                if adjustment is None:
                    continue
                try:
                    engine.tighten_stop(
                        account=account,
                        symbol=symbol,
                        new_stop=adjustment.new_stop,
                        now=started_at,
                        reason=adjustment.reason,
                        r_multiple=adjustment.r_multiple,
                    )
                except ValueError as exc:
                    execution_errors[f"{version}:trailing"] = str(exc)

        pair_feature = self._pair_feature(features, histories)
        for version, account in accounts.items():
            if not account.positions or version in closed_versions or version in blocked_versions:
                continue
            version_feature_values = self._feature_values_for_version(version, features)

            if version == "v2.6":
                first_symbol = next(iter(account.positions))
                exit_decision = should_exit_position(
                    account=account,
                    symbol=first_symbol,
                    feature=features.get(first_symbol),
                    all_features=version_feature_values,
                    now=started_at,
                    pair_feature=pair_feature,
                )
                if not exit_decision.close:
                    continue
                try:
                    engine.execute_pair_close(
                        account=account,
                        quotes=batch.quotes,
                        now=started_at,
                        reason=exit_decision.reason,
                    )
                except (KeyError, ValueError) as exc:
                    execution_errors[f"{version}:exit"] = str(exc)
                    self.ledger.append(
                        timestamp=started_at,
                        version=version,
                        event_type="EXECUTION_REJECTED",
                        payload={"reason": str(exc), "decision": exit_decision.reason},
                    )
                else:
                    closed_versions.add(version)
                    lifecycle_reasons[version] = exit_decision.reason
                continue

            for symbol in list(account.positions):
                exit_decision = should_exit_position(
                    account=account,
                    symbol=symbol,
                    feature=features.get(symbol),
                    all_features=version_feature_values,
                    now=started_at,
                    pair_feature=pair_feature,
                )
                if not exit_decision.close:
                    continue
                quote = batch.quotes.get(symbol)
                if quote is None:
                    execution_errors[f"{version}:exit"] = f"missing quote for {symbol}"
                    continue
                try:
                    engine.execute_close(
                        account=account,
                        symbol=symbol,
                        quote=quote,
                        now=started_at,
                        reason=exit_decision.reason,
                    )
                except (KeyError, ValueError) as exc:
                    execution_errors[f"{version}:exit"] = str(exc)
                    self.ledger.append(
                        timestamp=started_at,
                        version=version,
                        event_type="EXECUTION_REJECTED",
                        payload={"reason": str(exc), "decision": exit_decision.reason},
                    )
                else:
                    closed_versions.add(version)
                    lifecycle_reasons[version] = exit_decision.reason
                if version not in {"v2.8", "v2.9", "v3.11"}:
                    break

        eligible_quotes = self._eligible_quotes(engine, batch.quotes, started_at)
        eligible_features = {
            symbol: feature for symbol, feature in features.items() if symbol in eligible_quotes
        }
        v310_gate_outcomes: dict[str, str] = {}
        decisions = self._decisions(
            eligible_features,
            eligible_quotes,
            histories,
            started_at,
            v28_held_symbols=set(accounts["v2.8"].positions),
            v29_held_symbols=set(accounts["v2.9"].positions),
            v310_held_symbols=set(accounts["v3.10"].positions),
            v311_held_symbols=set(accounts["v3.11"].positions),
            v310_gate_outcomes=v310_gate_outcomes,
            commission_rate=engine.broker.commission_rate,
        )

        for version, decision in decisions.items():
            account = accounts[version]
            # Retire v2.9 prospectively. Never reset its drawdown protection or
            # re-enter it, even if the persisted risk guard is manually changed.
            if version == "v2.9":
                continue
            multi_position_versions = {"v2.8", "v2.9", "v3.11"}
            blocks_additional_position = (
                bool(account.positions) and version not in multi_position_versions
            )
            v28_at_capacity = version == "v2.8" and len(account.positions) >= V28_MAX_POSITIONS
            v29_at_capacity = version == "v2.9" and len(account.positions) >= V29_MAX_POSITIONS
            v311_at_capacity = (
                version == "v3.11" and len(account.positions) >= V311_MAX_POSITIONS
            )
            if (
                decision.action is not Action.OPEN
                or blocks_additional_position
                or v28_at_capacity
                or v29_at_capacity
                or v311_at_capacity
                or version in closed_versions
                or version in blocked_versions
            ):
                continue
            if version == "v3.5" and decision.symbol is not None:
                cooldown_until = active_v35_cooldown(account, decision.symbol, started_at)
                if cooldown_until is not None:
                    cooldown_reasons[version] = (
                        f"blocked:reentry_cooldown:{decision.symbol}:"
                        f"until={cooldown_until.isoformat()}"
                    )
                    self.ledger.append(
                        timestamp=started_at,
                        version=version,
                        event_type="ENTRY_COOLDOWN_BLOCKED",
                        payload={
                            "symbol": decision.symbol,
                            "until": cooldown_until.isoformat(),
                            "reason": "reentry_cooldown",
                        },
                    )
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
                    feature = eligible_features.get(decision.symbol)
                    engine.execute_open(
                        account=account,
                        decision=decision,
                        quote=eligible_quotes[decision.symbol],
                        now=started_at,
                        entry_regime=feature.regime if feature is not None else None,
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
        decision_reasons = {version: decision.reason for version, decision in decisions.items()}
        if v310_gate_outcomes and decisions["v3.10"].action is Action.HOLD:
            counts = Counter(v310_gate_outcomes.values())
            details = ",".join(f"{reason}:{counts[reason]}" for reason in sorted(counts))
            decision_reasons["v3.10"] += f"; gate_outcomes={details}"
        for version, reason in lifecycle_reasons.items():
            next_reason = decision_reasons.get(version, "none")
            decision_reasons[version] = f"closed:{reason}; next={next_reason}"
        for version, reason in protection_reasons.items():
            decision_reasons[version] = f"blocked:{reason}"
        for version, reason in cooldown_reasons.items():
            decision_reasons[version] = reason
        summary = RuntimeRunSummary(
            started_at=started_at,
            finished_at=finished_at,
            status=status,
            universe_size=len(self.instruments),
            tradable_quotes=len(eligible_quotes),
            decisions=decision_reasons,
            errors=execution_errors,
        )
        self.store.record_run(summary)
        return summary

    @staticmethod
    def _close_for_protection(
        *,
        engine: PaperTradingEngine,
        account: PaperAccount,
        quotes: dict[str, MarketQuote],
        now: datetime,
        reason: str,
    ) -> list[str]:
        if account.version == "v2.6" and account.positions:
            return engine.execute_pair_close(
                account=account,
                quotes=quotes,
                now=now,
                reason=reason,
                event_type="RISK_PROTECTION_CLOSE",
            )
        closed: list[str] = []
        for symbol in list(account.positions):
            quote = quotes.get(symbol)
            if quote is None:
                raise ValueError(f"missing executable quote for protected position {symbol}")
            engine.execute_close(
                account=account,
                symbol=symbol,
                quote=quote,
                now=now,
                reason=reason,
                event_type="RISK_PROTECTION_CLOSE",
            )
            closed.append(symbol)
        return closed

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

    @staticmethod
    def _feature_values_for_version(
        version: str,
        features: dict[str, MarketFeatures],
    ) -> list[MarketFeatures]:
        if version == "v2.9":
            return [feature for symbol, feature in features.items() if symbol in V29_CRYPTO_SYMBOLS]
        legacy_symbols = {instrument.symbol for instrument in DEFAULT_UNIVERSE}
        return [feature for symbol, feature in features.items() if symbol in legacy_symbols]

    def _pair_feature(
        self,
        features: dict[str, MarketFeatures],
        histories: dict[str, list[MarketObservation]],
    ) -> MarketFeatures | None:
        btc = features.get("BTC/USD")
        eth = features.get("ETH/USD")
        if btc is None or eth is None:
            return None
        return self.feature_builder.build_pair(
            btc,
            histories.get("BTC/USD", []),
            histories.get("ETH/USD", []),
        )

    def _decisions(
        self,
        features: dict[str, MarketFeatures],
        quotes: dict[str, MarketQuote],
        histories: dict[str, list[MarketObservation]],
        now: datetime,
        *,
        v28_held_symbols: set[str] | None = None,
        v29_held_symbols: set[str] | None = None,
        v310_held_symbols: set[str] | None = None,
        v311_held_symbols: set[str] | None = None,
        v310_gate_outcomes: dict[str, str] | None = None,
        commission_rate: float = 0.001,
    ) -> dict[str, StrategyDecision]:
        legacy_symbols = {instrument.symbol for instrument in DEFAULT_UNIVERSE}
        legacy_features = {
            symbol: feature for symbol, feature in features.items() if symbol in legacy_symbols
        }
        legacy_quotes = {
            symbol: quote for symbol, quote in quotes.items() if symbol in legacy_symbols
        }
        values = list(legacy_features.values())
        control = [item for item in values if item.symbol in {"BTC/USD", "ETH/USD"}]
        eth = legacy_features.get("ETH/USD")
        pair_first = self._pair_feature(legacy_features, histories)
        decisions = {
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
            "v2.7": StrategyRegistry.random_control(now=now, eligible_quotes=legacy_quotes),
            "v2.8": next_global_rotation_decision(values, held_symbols=v28_held_symbols or set()),
            # Keep original v2.9 logic available for offline auditing in v29.py,
            # but never issue new v2.9 runtime entries after retirement.
            "v2.9": StrategyDecision("v2.9", Action.HOLD, reason="retired_after_max_drawdown"),
            "v3.11": next_liquidity_probe_decision(
                features,
                histories,
                quotes,
                now=now,
                commission_rate=commission_rate,
                held_symbols=v311_held_symbols or set(),
            ),
            "v3.10": next_forward_cost_guard_decision(
                features,
                histories,
                quotes,
                now=now,
                commission_rate=commission_rate,
                held_symbols=v310_held_symbols or set(),
                gate_outcomes=v310_gate_outcomes,
            ),
            "v3.0": ResearchStrategyRegistry.quantconnect_momentum(values),
            "v3.1": ResearchStrategyRegistry.freqtrade_ema_trend(legacy_features, histories),
            "v3.2": ResearchStrategyRegistry.jesse_rsi2(legacy_features, histories),
            "v3.3": ResearchStrategyRegistry.nautilus_ema_atr(legacy_features, histories),
            "v3.4": ResearchStrategyRegistry.hummingbot_market_making_scout(legacy_quotes),
            "v3.5": ResearchStrategyRegistry.cost_aware_anti_overtrading(
                legacy_features,
                legacy_quotes,
                commission_rate=commission_rate,
            ),
            "v3.6": ResearchStrategyRegistry.persistent_cost_aware_trend(
                legacy_features,
                histories,
                legacy_quotes,
                commission_rate=commission_rate,
            ),
            "v3.7": ResearchStrategyRegistry.crypto_activity_trend(
                legacy_features,
                legacy_quotes,
                commission_rate=commission_rate,
            ),
            "v3.8": ResearchStrategyRegistry.crypto_activity_reversion(
                legacy_features,
                legacy_quotes,
                commission_rate=commission_rate,
            ),
            "v3.9": ResearchStrategyRegistry.crypto_activity_rotation(
                legacy_features,
                legacy_quotes,
                commission_rate=commission_rate,
            ),
        }
        return decisions


def _best(features: list[MarketFeatures], attribute: str) -> MarketFeatures:
    if not features:
        return MarketFeatures(symbol="UNAVAILABLE", regime=Regime.MIXED)
    return max(features, key=lambda item: abs(float(getattr(item, attribute))))
