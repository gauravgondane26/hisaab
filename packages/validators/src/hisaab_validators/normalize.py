"""Normalization applied before comparing values (PLAN.md section 6)."""

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

PAISE = Decimal("0.01")
_CURRENCY = re.compile(r"₹|\bRs\.?|\bINR\b", re.IGNORECASE)
DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d")


def normalize_amount(value: str | Decimal | int) -> Decimal:
    """Strip currency marks and commas, parse to Decimal, quantize to 2 places."""
    if isinstance(value, float):
        raise TypeError("amounts must never be floats")
    text = _CURRENCY.sub("", str(value)).replace(",", "").strip()
    try:
        # quantize raises for infinities and for values too large to hold two places
        amount = Decimal(text).quantize(PAISE, ROUND_HALF_UP)
    except InvalidOperation:
        raise ValueError(f"not an amount: {value!r}") from None
    if amount.is_nan():
        raise ValueError(f"not an amount: {value!r}")
    return amount


def normalize_date(value: str | date) -> date:
    """Parse common Indian date formats; `.isoformat()` gives YYYY-MM-DD."""
    if isinstance(value, date):
        return value
    text = value.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"not a recognised date: {value!r}")


def normalize_gstin(value: str) -> str:
    return re.sub(r"\s+", "", value).upper()


def normalize_name(value: str) -> str:
    return " ".join(value.split()).casefold()
