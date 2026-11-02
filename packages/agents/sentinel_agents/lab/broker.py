# ruff: noqa: I001
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .models import Action, Fill, MarketQuote, PaperAccount, Position, Side
from .quality import DataQualityPolicy


MAX_PAPER_ORDER_NOTIONAL_USD = 300.0


@dataclass(frozen=True, slots=True)
class PaperBroker:
    commission_rate: float = 0.001
    quality_policy: DataQualityPolicy = DataQualityPolicy()

    def open_position(
        self,
        *,
        account: PaperAccount,
        quote: MarketQuote,
        side: Side,
        notional: float,
        stop_distance_pct: float,
        now: datetime,
        max_spread_pct: float = 0.0015,
        pair_id: str | None = None,
        entry_reason: str | None = None,
        entry_regime: str | None = None,
    ) -> Fill:
        if notional <= 0:
            raise ValueError("notional must be positive")
        notional = min(notional, MAX_PAPER_ORDER_NOTIONAL_USD)
        entry_price = quote.ask if side is Side.LONG else quote.bid
        quantity = notional / entry_price
        quality = self.quality_policy.check_new_entry(
            quote,
            now,
            max_spread_pct=max_spread_pct,
            required_quantity=quantity,
            side_is_buy=side is Side.LONG,
        )
        if not quality.tradable:
            raise ValueError(f"quote is not tradable: {quality.reason}")
        if account.cash < notional:
            raise ValueError("insufficient paper cash")
        if quote.symbol in account.positions:
            raise ValueError("position already exists")

        fee = notional * self.commission_rate
        if account.cash < notional + fee:
            raise ValueError("insufficient paper cash for fee")
        stop_price = (
            entry_price * (1.0 - stop_distance_pct)
            if side is Side.LONG
            else entry_price * (1.0 + stop_distance_pct)
        )
        initial_risk_at_stop = abs(entry_price - stop_price) * quantity
        account.cash -= notional + fee
        account.fees += fee
        account.positions[quote.symbol] = Position(
            symbol=quote.symbol,
            side=side,
            quantity=quantity,
            entry_price=entry_price,
            stop_price=stop_price,
            notional=notional,
            opened_at=now,
            entry_fee=fee,
            pair_id=pair_id,
            initial_stop_price=stop_price,
            initial_risk_at_stop=initial_risk_at_stop,
            entry_reason=entry_reason,
            entry_regime=entry_regime,
        )
        return Fill(
            version=account.version,
            symbol=quote.symbol,
            side=side,
            quantity=quantity,
            price=entry_price,
            notional=notional,
            fee=fee,
            timestamp=now,
            action=Action.OPEN,
        )

    def close_position(
        self,
        *,
        account: PaperAccount,
        quote: MarketQuote,
        now: datetime,
    ) -> Fill:
        position = account.positions.get(quote.symbol)
        if position is None:
            raise ValueError("position does not exist")
        quality = self.quality_policy.check_existing_position(quote, now)
        if not quality.tradable:
            raise ValueError(f"position quote is not executable: {quality.reason}")

        exit_price = quote.bid if position.side is Side.LONG else quote.ask
        direction = 1.0 if position.side is Side.LONG else -1.0
        gross_pnl = direction * position.quantity * (exit_price - position.entry_price)
        exit_notional = max(0.0, position.notional + gross_pnl)
        fee = exit_notional * self.commission_rate
        realized = gross_pnl - position.entry_fee - fee
        account.cash += exit_notional - fee
        account.realized_pnl += realized
        account.fees += fee
        del account.positions[quote.symbol]
        account.peak_equity = max(account.peak_equity, account.equity())
        return Fill(
            version=account.version,
            symbol=quote.symbol,
            side=position.side,
            quantity=position.quantity,
            price=exit_price,
            notional=exit_notional,
            fee=fee,
            timestamp=now,
            action=Action.CLOSE,
            realized_pnl=realized,
        )

    def stop_breached(self, position: Position, quote: MarketQuote) -> bool:
        if position.side is Side.LONG:
            return quote.bid <= position.stop_price
        return quote.ask >= position.stop_price
