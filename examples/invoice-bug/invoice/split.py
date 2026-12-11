"""Split an invoice between payers and price lines with VAT.

This module ships with three real bugs on purpose: it is the demo task
Tryout hands to competing agents.
"""
from decimal import Decimal


def split_amount(total_cents: int, payers: int) -> list[int]:
    """Split total_cents between payers so the parts add up to the total exactly
    and no two parts differ by more than one cent."""
    if payers <= 0:
        raise ValueError("payers must be positive")
    share = round(total_cents / payers)
    return [share] * payers


def apply_discount(price_cents: int, percent: float) -> int:
    """Price after a percentage discount. Percent is clamped to 0..100."""
    return int(price_cents * (1 - percent / 100))


def with_vat(net_cents: int, vat_percent: int) -> int:
    """Gross price: net plus VAT, rounded half-up to a whole cent."""
    gross = Decimal(net_cents) * (Decimal(100 + vat_percent) / Decimal(100))
    return int(gross)
