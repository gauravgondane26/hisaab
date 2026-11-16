import pytest

from hisaab_schemas import InvoiceExtraction
from hisaab_validators.gstin import check_gstins, gstin_error

VALID = [
    # Public registrations of listed companies, from GSTIN lookup sites (gstzen.in).
    "27AAACM3025E1ZZ",
    "33AAACL6442L1ZH",
    "29AAACI1681G1ZL",
    "27AAACI1681G1ZP",
    "27AAPFU0939F1ZV",  # widely used documentation example
]


@pytest.mark.parametrize("gstin", VALID)
def test_known_valid_gstins_pass(gstin: str) -> None:
    assert gstin_error(gstin) is None


@pytest.mark.parametrize(
    ("gstin", "problem"),
    [
        ("27AAACM3025E1Z", "length"),  # 14 chars
        ("27AAACM3025E1ZZZ", "length"),  # 16 chars
        ("00AAACM3025E1ZZ", "state code"),
        ("45AAACM3025E1ZZ", "state code"),
        ("27AAAC13025E1ZZ", "PAN"),  # digit where a letter belongs
        ("27AAACM302EE1ZZ", "PAN"),  # letter where a digit belongs
        ("27AAACM3025E0ZZ", "entity"),  # entity digit 0 not allowed
        ("27AAACM3025E1YZ", "Z"),
        ("27AAACM3025E1ZA", "checksum"),
        ("27aaacm3025e1zz", "PAN"),  # validators see normalized input; lowercase is invalid
    ],
)
def test_invalid_gstins_fail_with_reason(gstin: str, problem: str) -> None:
    error = gstin_error(gstin)
    assert error is not None and problem in error


def test_check_gstins_one_result_per_present_field() -> None:
    ext = InvoiceExtraction(seller_gstin=VALID[0], buyer_gstin="27AAACM3025E1ZA")
    results = {r.fields: r for r in check_gstins(ext)}
    assert results[("seller_gstin",)].passed
    assert not results[("buyer_gstin",)].passed


def test_check_gstins_skips_missing_fields() -> None:
    results = check_gstins(InvoiceExtraction(seller_gstin=VALID[0]))
    assert [r.fields for r in results] == [("seller_gstin",)]
    assert check_gstins(InvoiceExtraction()) == []
