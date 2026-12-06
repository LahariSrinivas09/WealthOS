"""Deterministic Decimal arithmetic helpers for monetary and portfolio accounting."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Union

MONEY_QUANT = Decimal("0.01")
PRICE_QUANT = Decimal("0.0001")
QTY_QUANT = Decimal("0.000001")
PCT_QUANT = Decimal("0.0001")
ZERO = Decimal("0")
ONE = Decimal("1")
BPS_DIVISOR = Decimal("10000")

NumericLike = Union[Decimal, int, float, str]


def to_decimal(value: NumericLike) -> Decimal:
    """Convert numeric input safely to Decimal via string representation for floats."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    return Decimal(value)


def q_money(value: NumericLike) -> Decimal:
    """Quantize monetary values to 2 decimal places using ROUND_HALF_UP."""
    return to_decimal(value).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def q_price(value: NumericLike) -> Decimal:
    """Quantize unit asset prices to 4 decimal places."""
    return to_decimal(value).quantize(PRICE_QUANT, rounding=ROUND_HALF_UP)


def q_qty(value: NumericLike) -> Decimal:
    """Quantize asset unit quantities to 6 decimal places."""
    return to_decimal(value).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)


def q_pct(value: NumericLike) -> Decimal:
    """Quantize weights/percentages (0.0000 to 1.0000) to 4 decimal places."""
    return to_decimal(value).quantize(PCT_QUANT, rounding=ROUND_HALF_UP)
