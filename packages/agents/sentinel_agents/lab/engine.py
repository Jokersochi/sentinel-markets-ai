from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from .broker import PaperBroker
from .ledger import SQLiteLedger
from .models import MarketQuote, PaperAccount, Position, Regime, Side, StrategyDecision
from .quality import DataQualityPolicy
from .reentry_cooldown import active_v35_cooldown, cooldown_expiry_for_close
from .risk import RiskEngine
from .strategies import SPECS


@dataclass(slots=True)
class PaperTradingEngine:
    ledger: SQLiteLedger
    broker: PaperBroker = PaperBroker()
    risk_engine: RiskEngine = RiskEngine()
    quality_policy: DataQualityPolicy = DataQualityPolicy()

    def load_or_create_account(self, version: str) -> PaperAccount:
        if version not in SPECS:
            raise KeyError(f"unknown strategy version: {version}")
        account = self.ledger.load_account(version)
        if account is not None:
            return account
        return PaperAccount(version=version)

    def execute_open(
        self,
        *,
        account: PaperAccount,
        decision: StrategyDecision,
        quote: MarketQuote,
        now: datetime,
        entry_regime: Regime | None = None,
        max_spread_pct: float = 0.0015,
    ) -> None:
        if decision.symbol is None or decision.side is None:
            raise ValueError("open decision requires symbol and side")
        if decision.stop_distance_pct is None or decision.risk_fraction is None:
            raise ValueError("open decision requires risk and stop distance")
        cooldown_until = active_v35_cooldown(account, decision.symbol, now)
        if cooldown_until is not None:
            raise ValueError(f"reentry_cooldown_active_until:{cooldown_until.isoformat()}")
        limits = SPECS[account.version].limits
        sizing = self.risk_engine.size_position(
            account=account,
            limits=limits,
            stop_distance_pct=decision.stop_distance_pct,
            requested_risk_fraction=decision.risk_fraction,
            requested_notional_fraction=decision.notional_fraction,
        )
        if sizing.notional <= 0:
            self.ledger.append(
                timestamp=now,
                version=account.version,
                event_type="NO_TRADE",
                payload={"reason": "risk_sizing_zero", "symbol": decision.symbol},
            )
            return
        fill = self.broker.open_position(
            account=account,
            quote=quote,
            side=decision.side,
            notional=sizing.notional,
            stop_distance_pct=decision.stop_distance_pct,
            now=now,
            max_spread_pct=max_spread_pct,
            entry_reason=decision.reason,
            entry_regime=entry_regime.value if entry_regime is not None else None,
        )
        position = account.positions[fill.symbol]
        self.ledger.append(
            timestamp=now,
            version=account.version,
            event_type="OPEN",
            payload={
                "symbol": fill.symbol,
                "side": fill.side.value,
                "quantity": fill.quantity,
                "price": fill.price,
                "notional": fill.notional,
                "entry_fee": fill.fee,
                "execution": _execution_metrics(
                    quote=quote,
                    quantity=fill.quantity,
                    side_is_buy=fill.side is Side.LONG,
                    commission=fill.fee,
                ),
                "initial_stop_price": position.initial_stop_price,
                "initial_risk_at_stop": position.initial_risk_at_stop,
                "entry_regime": position.entry_regime,
                "reason": decision.reason,
            },
        )
        self.ledger.save_account(account, now)

    def tighten_stop(
        self,
        *,
        account: PaperAccount,
        symbol: str,
        new_stop: float,
        now: datetime,
        reason: str,
        r_multiple: float,
    ) -> bool:
        position = account.positions.get(symbol)
        if position is None:
            raise ValueError("position does not exist")
        if position.side is Side.LONG:
            if new_stop <= position.stop_price:
                return False
        elif new_stop >= position.stop_price:
            return False
        old_stop = position.stop_price
        position.stop_price = new_stop
        self.ledger.append(
            timestamp=now,
            version=account.version,
            event_type="STOP_TIGHTENED",
            payload={
                "symbol": symbol,
                "side": position.side.value,
                "old_stop": old_stop,
                "new_stop": new_stop,
                "initial_stop_price": position.initial_stop_price,
                "entry_price": position.entry_price,
                "entry_regime": position.entry_regime,
                "r_multiple": r_multiple,
                "reason": reason,
            },
        )
        self.ledger.save_account(account, now)
        return True

    def execute_close(
        self,
        *,
        account: PaperAccount,
        symbol: str,
        quote: MarketQuote,
        now: datetime,
        reason: str,
        event_type: str = "SIGNAL_CLOSE",
    ) -> None:
        position = account.positions.get(symbol)
        if position is None:
            raise ValueError("position does not exist")
        fill = self.broker.close_position(account=account, quote=quote, now=now)
        cooldown_until = cooldown_expiry_for_close(account, event_type, now)
        initial_risk = position.initial_risk_at_stop
        r_multiple = (
            fill.realized_pnl / initial_risk
            if initial_risk is not None and initial_risk > 0
            else None
        )
        self.ledger.append(
            timestamp=now,
            version=account.version,
            event_type=event_type,
            payload={
                "symbol": fill.symbol,
                "side": fill.side.value,
                "entry_price": position.entry_price,
                "exit_price": fill.price,
                "quantity": position.quantity,
                "entry_fee": position.entry_fee,
                "exit_fee": fill.fee,
                "total_fees": position.entry_fee + fill.fee,
                "execution": _execution_metrics(
                    quote=quote,
                    quantity=position.quantity,
                    side_is_buy=position.side is Side.SHORT,
                    commission=fill.fee,
                ),
                "initial_stop_price": position.initial_stop_price,
                "initial_risk_at_stop": initial_risk,
                "realized_pnl": fill.realized_pnl,
                "r_multiple": r_multiple,
                "entry_reason": position.entry_reason,
                "entry_regime": position.entry_regime,
                "reason": reason,
                **(
                    {"reentry_cooldown_until": cooldown_until.isoformat()}
                    if cooldown_until is not None
                    else {}
                ),
            },
        )
        if cooldown_until is not None:
            account.reentry_cooldown_until[fill.symbol] = cooldown_until
        self.ledger.save_account(account, now)

    def execute_pair_open(
        self,
        *,
        account: PaperAccount,
        decision: StrategyDecision,
        first_quote: MarketQuote,
        second_quote: MarketQuote,
        now: datetime,
        max_spread_pct: float = 0.0015,
    ) -> None:
        if account.version != "v2.6":
            raise ValueError("pair execution is reserved for v2.6")
        if (
            decision.symbol is None
            or decision.side is None
            or decision.pair_symbol is None
            or decision.pair_side is None
        ):
            raise ValueError("pair decision requires both legs")
        if first_quote.symbol != decision.symbol or second_quote.symbol != decision.pair_symbol:
            raise ValueError("pair quotes do not match decision")
        if decision.risk_fraction is None:
            raise ValueError("pair decision requires risk fraction")

        pair_notional = account.equity() * min(decision.notional_fraction or 0.20, 0.40)
        leg_notional = pair_notional / 2.0
        first_price = first_quote.ask if decision.side is Side.LONG else first_quote.bid
        second_price = second_quote.ask if decision.pair_side is Side.LONG else second_quote.bid
        first_quantity = leg_notional / first_price
        second_quantity = leg_notional / second_price
        first_quality = self.quality_policy.check_new_entry(
            first_quote,
            now,
            max_spread_pct=max_spread_pct,
            required_quantity=first_quantity,
            side_is_buy=decision.side is Side.LONG,
        )
        second_quality = self.quality_policy.check_new_entry(
            second_quote,
            now,
            max_spread_pct=max_spread_pct,
            required_quantity=second_quantity,
            side_is_buy=decision.pair_side is Side.LONG,
        )
        if not first_quality.tradable or not second_quality.tradable:
            raise ValueError(
                f"pair is not atomically tradable: {first_quality.reason}/{second_quality.reason}"
            )
        required_cash = pair_notional * (1.0 + self.broker.commission_rate)
        if account.cash < required_cash:
            raise ValueError("insufficient paper cash for pair")

        pair_id = f"{account.version}:{now.isoformat()}:{decision.symbol}:{decision.pair_symbol}"
        first_fill = self.broker.open_position(
            account=account,
            quote=first_quote,
            side=decision.side,
            notional=leg_notional,
            stop_distance_pct=decision.stop_distance_pct or 0.01,
            now=now,
            max_spread_pct=max_spread_pct,
            pair_id=pair_id,
            entry_reason=decision.reason,
            entry_regime=Regime.RANGE.value,
        )
        try:
            second_fill = self.broker.open_position(
                account=account,
                quote=second_quote,
                side=decision.pair_side,
                notional=leg_notional,
                stop_distance_pct=decision.stop_distance_pct or 0.01,
                now=now,
                max_spread_pct=max_spread_pct,
                pair_id=pair_id,
                entry_reason=decision.reason,
                entry_regime=Regime.RANGE.value,
            )
        except Exception:
            self.broker.close_position(account=account, quote=first_quote, now=now)
            raise
        first_position = account.positions[first_fill.symbol]
        second_position = account.positions[second_fill.symbol]
        total_initial_risk = sum(
            item.initial_risk_at_stop or 0.0 for item in (first_position, second_position)
        )
        self.ledger.append(
            timestamp=now,
            version=account.version,
            event_type="PAIR_OPEN",
            payload={
                "pair_id": pair_id,
                "first_symbol": first_fill.symbol,
                "first_side": first_fill.side.value,
                "first_price": first_fill.price,
                "first_execution": _execution_metrics(
                    quote=first_quote,
                    quantity=first_fill.quantity,
                    side_is_buy=first_fill.side is Side.LONG,
                    commission=first_fill.fee,
                ),
                "first_initial_stop_price": first_position.initial_stop_price,
                "second_symbol": second_fill.symbol,
                "second_side": second_fill.side.value,
                "second_price": second_fill.price,
                "second_execution": _execution_metrics(
                    quote=second_quote,
                    quantity=second_fill.quantity,
                    side_is_buy=second_fill.side is Side.LONG,
                    commission=second_fill.fee,
                ),
                "second_initial_stop_price": second_position.initial_stop_price,
                "gross_notional": pair_notional,
                "entry_fees": first_fill.fee + second_fill.fee,
                "initial_risk_at_stop": total_initial_risk,
                "entry_regime": Regime.RANGE.value,
                "reason": decision.reason,
            },
        )
        self.ledger.save_account(account, now)

    def execute_pair_close(
        self,
        *,
        account: PaperAccount,
        quotes: Mapping[str, MarketQuote],
        now: datetime,
        reason: str,
        event_type: str = "PAIR_SIGNAL_CLOSE",
    ) -> list[str]:
        positions = self._active_pair_positions(account)
        if len(positions) != 2:
            raise ValueError("pair account must contain exactly two linked positions")

        for position in positions:
            quote = quotes.get(position.symbol)
            if quote is None:
                raise ValueError(f"missing executable quote for pair leg {position.symbol}")
            quality = self.quality_policy.check_existing_position(quote, now)
            if not quality.tradable:
                raise ValueError(f"pair leg {position.symbol} is not executable: {quality.reason}")

        entry_fees = sum(position.entry_fee for position in positions)
        initial_risk = sum(position.initial_risk_at_stop or 0.0 for position in positions)
        fills = [
            self.broker.close_position(
                account=account,
                quote=quotes[position.symbol],
                now=now,
            )
            for position in positions
        ]
        realized_pnl = sum(fill.realized_pnl for fill in fills)
        exit_fees = sum(fill.fee for fill in fills)
        r_multiple = realized_pnl / initial_risk if initial_risk > 0 else None
        pair_id = positions[0].pair_id
        executions = [
            {
                "symbol": fill.symbol,
                **_execution_metrics(
                    quote=quotes[position.symbol],
                    quantity=fill.quantity,
                    side_is_buy=position.side is Side.SHORT,
                    commission=fill.fee,
                ),
            }
            for position, fill in zip(positions, fills, strict=True)
        ]
        self.ledger.append(
            timestamp=now,
            version=account.version,
            event_type=event_type,
            payload={
                "pair_id": pair_id,
                "symbols": [fill.symbol for fill in fills],
                "entry_fees": entry_fees,
                "exit_fees": exit_fees,
                "total_fees": entry_fees + exit_fees,
                "executions": executions,
                "initial_risk_at_stop": initial_risk or None,
                "realized_pnl": realized_pnl,
                "r_multiple": r_multiple,
                "entry_reason": positions[0].entry_reason,
                "entry_regime": positions[0].entry_regime,
                "reason": reason,
            },
        )
        self.ledger.save_account(account, now)
        return [fill.symbol for fill in fills]

    def process_stops(
        self, *, account: PaperAccount, quotes: Mapping[str, MarketQuote], now: datetime
    ) -> list[str]:
        closed: list[str] = []
        handled_pairs: set[str] = set()
        for symbol, position in list(account.positions.items()):
            if position.pair_id is not None:
                if position.pair_id in handled_pairs:
                    continue
                handled_pairs.add(position.pair_id)
                pair_positions = [
                    item for item in account.positions.values() if item.pair_id == position.pair_id
                ]
                if len(pair_positions) != 2:
                    self.ledger.append(
                        timestamp=now,
                        version=account.version,
                        event_type="DATA_DEGRADED",
                        payload={"pair_id": position.pair_id, "reason": "incomplete_pair_state"},
                    )
                    continue
                pair_ready = True
                for pair_position in pair_positions:
                    quote = quotes.get(pair_position.symbol)
                    if quote is None:
                        pair_ready = False
                        break
                    quality = self.quality_policy.check_existing_position(quote, now)
                    if not quality.tradable:
                        pair_ready = False
                        self.ledger.append(
                            timestamp=now,
                            version=account.version,
                            event_type="DATA_DEGRADED",
                            payload={
                                "symbol": pair_position.symbol,
                                "reason": quality.reason,
                            },
                        )
                        break
                if not pair_ready:
                    continue
                if any(
                    self.broker.stop_breached(pair_position, quotes[pair_position.symbol])
                    for pair_position in pair_positions
                ):
                    closed.extend(
                        self.execute_pair_close(
                            account=account,
                            quotes=quotes,
                            now=now,
                            reason="pair_stop_breached",
                            event_type="PAIR_STOP_CLOSE",
                        )
                    )
                continue

            quote = quotes.get(symbol)
            if quote is None:
                continue
            quality = self.quality_policy.check_existing_position(quote, now)
            if not quality.tradable:
                self.ledger.append(
                    timestamp=now,
                    version=account.version,
                    event_type="DATA_DEGRADED",
                    payload={"symbol": symbol, "reason": quality.reason},
                )
                continue
            if self.broker.stop_breached(position, quote):
                self.execute_close(
                    account=account,
                    symbol=symbol,
                    quote=quote,
                    now=now,
                    reason="stop_breached",
                    event_type="STOP_CLOSE",
                )
                closed.append(symbol)
        return closed

    def checkpoint(self, accounts: Mapping[str, PaperAccount], now: datetime) -> None:
        for account in accounts.values():
            self.ledger.save_account(account, now)
        self.ledger.append(
            timestamp=now,
            version="SYSTEM",
            event_type="CHECKPOINT",
            payload={"versions": sorted(accounts)},
        )

    @staticmethod
    def _active_pair_positions(account: PaperAccount) -> list[Position]:
        linked = [
            position for position in account.positions.values() if position.pair_id is not None
        ]
        if not linked:
            return []
        pair_id = linked[0].pair_id
        return [position for position in linked if position.pair_id == pair_id]


def _execution_metrics(
    *,
    quote: MarketQuote,
    quantity: float,
    side_is_buy: bool,
    commission: float,
) -> dict[str, float | str | None]:
    """Capture immutable execution context for new PAPER fills only."""
    fill_price = quote.ask if side_is_buy else quote.bid
    book_size = quote.ask_size if side_is_buy else quote.bid_size
    midpoint_spread_cost = abs(fill_price - quote.midpoint) * quantity
    top_book_utilization = quantity / book_size if book_size is not None and book_size > 0 else None
    return {
        "quote_timestamp": quote.timestamp.isoformat(),
        "fill_side": "ask" if side_is_buy else "bid",
        "bid": quote.bid,
        "ask": quote.ask,
        "bid_size": quote.bid_size,
        "ask_size": quote.ask_size,
        "spread_bps": quote.spread_pct * 10_000.0,
        "midpoint": quote.midpoint,
        "fill_price": fill_price,
        "midpoint_spread_cost": midpoint_spread_cost,
        "commission": commission,
        "top_book_size": book_size,
        "top_book_utilization": top_book_utilization,
    }
