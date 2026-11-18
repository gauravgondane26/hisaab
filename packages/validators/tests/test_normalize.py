from datetime import date
from decimal import Decimal

import pytest

from hisaab_validators.normalize import (
    normalize_amount,
    normalize_date,
    normalize_gstin,
    normalize_name,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("₹ 4,35,451.10", "435451.10"),
        ("Rs. 1,234", "1234.00"),
        ("INR 12,345,678.9", "12345678.90"),
        ("  999.995 ", "1000.00"),  # quantize half-up to paise
        ("-0.31", "-0.31"),
        (Decimal("7.5"), "7.50"),
        (42, "42.00"),
    ],
)
def test_normalize_amount(raw, expected: str) -> None:
    result = normalize_amount(raw)
    assert result == Decimal(expected)
    assert result.as_tuple().exponent == -2


@pytest.mark.parametrize(
    "raw", ["", "abc", "1.2.3", "₹", "NaN", "sNaN", "Infinity", "-inf", "1e40"]
)
def test_normalize_amount_rejects_garbage(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_amount(raw)


def test_normalize_amount_rejects_float() -> None:
    with pytest.raises(TypeError):
        normalize_amount(1.1)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "raw",
    ["17/12/2025", "17-12-2025", "17 Dec 2025", "17 December 2025", "2025-12-17", " 17/12/2025 "],
)
def test_normalize_date_formats(raw: str) -> None:
    assert normalize_date(raw) == date(2025, 12, 17)


@pytest.mark.parametrize("raw", ["31/02/2025", "2025/12/17", "12/31/2025", "yesterday", ""])
def test_normalize_date_rejects_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_date(raw)


def test_normalize_gstin() -> None:
    assert normalize_gstin(" 27aaacm 3025e1zz ") == "27AAACM3025E1ZZ"


def test_normalize_name() -> None:
    assert normalize_name("  Uppal   Industries\n") == normalize_name("UPPAL INDUSTRIES")
