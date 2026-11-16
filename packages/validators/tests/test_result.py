import pytest

from hisaab_validators.result import ValidationResult


def test_result_carries_implicated_fields() -> None:
    r = ValidationResult("totals", passed=False, reason="off by 2.00", fields=("grand_total",))
    assert not r.passed
    assert r.fields == ("grand_total",)


def test_result_is_immutable() -> None:
    r = ValidationResult("totals", passed=True, reason="ok", fields=("grand_total",))
    with pytest.raises(AttributeError):
        r.passed = False  # type: ignore[misc]
