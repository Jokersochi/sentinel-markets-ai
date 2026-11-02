"""Exact decimal helpers for paper accounting."""

from decimal import ROUND_HALF_UP, Decimal

MONEY_QUANTUM = Decimal("0.000001")
QUANTITY_QUANTUM = Decimal("0.0000000001")
ZERO = Decimal("0")
ONE_HUNDRED = Decimal("100")
TEN_THOUSAND = Decimal("10000")


def money(value: Decimal) -> Decimal:
    """Round persisted USD values consistently."""

    return value.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def quantity(value: Decimal) -> Decimal:
    """Round quantities to the database precision."""

    return value.quantize(QUANTITY_QUANTUM, rounding=ROUND_HALF_UP)
