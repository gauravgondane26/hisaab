from decimal import Decimal

import pytest

from hisaab_schemas import InvoiceExtraction, LineItem
from hisaab_validators.tax import check_tax_consistency
from hisaab_validators.totals import check_grand_total, check_line_items_total

MH_1 = "27AAACM3025E1ZZ"  # Maharashtra
MH_2 = "27AAACI1681G1ZP"  # Maharashtra
KA = "29AAACI1681G1ZL"  # Karnataka

D = Decimal


def ext(**kw) -> InvoiceExtraction:
    return InvoiceExtraction(**kw)


# --- tax consistency ---


def test_intra_state_with_equal_cgst_sgst_passes() -> None:
    r = check_tax_consistency(
        ext(seller_gstin=MH_1, buyer_gstin=MH_2, cgst=D("9"), sgst=D("9"), igst=D("0"))
    )
    assert r is not None and r.passed


def test_intra_state_missing_igst_counts_as_zero() -> None:
    r = check_tax_consistency(ext(seller_gstin=MH_1, buyer_gstin=MH_2, cgst=D("9"), sgst=D("9")))
    assert r is not None and r.passed


@pytest.mark.parametrize(
    ("cgst", "sgst", "igst"),
    [("9", "8", "0"), ("9", "9", "18"), ("0", "0", "18")],
)
def test_intra_state_violations_fail(cgst: str, sgst: str, igst: str) -> None:
    r = check_tax_consistency(
        ext(seller_gstin=MH_1, buyer_gstin=MH_2, cgst=D(cgst), sgst=D(sgst), igst=D(igst))
    )
    assert r is not None and not r.passed


def test_inter_state_with_only_igst_passes() -> None:
    r = check_tax_consistency(
        ext(seller_gstin=MH_1, buyer_gstin=KA, cgst=D("0"), sgst=D("0"), igst=D("18"))
    )
    assert r is not None and r.passed


def test_inter_state_with_cgst_fails_and_implicates_tax_and_gstin_fields() -> None:
    r = check_tax_consistency(
        ext(seller_gstin=MH_1, buyer_gstin=KA, cgst=D("9"), sgst=D("9"), igst=D("0"))
    )
    assert r is not None and not r.passed
    assert set(r.fields) == {"seller_gstin", "buyer_gstin", "cgst", "sgst", "igst"}


def test_tax_consistency_skipped_without_both_gstins() -> None:
    assert check_tax_consistency(ext(seller_gstin=MH_1, cgst=D("9"), sgst=D("9"))) is None


# --- totals ---


def items(*values: str) -> list[LineItem]:
    return [
        LineItem(description="x", hsn_sac="8471", quantity=D("1"), rate=D(v), taxable_value=D(v))
        for v in values
    ]


def test_line_items_sum_to_taxable_total() -> None:
    r = check_line_items_total(ext(taxable_total=D("300.00"), line_items=items("100.00", "200.00")))
    assert r is not None and r.passed
    assert set(r.fields) == {"line_items", "taxable_total"}


def test_line_items_mismatch_fails() -> None:
    r = check_line_items_total(ext(taxable_total=D("310.00"), line_items=items("100.00", "200.00")))
    assert r is not None and not r.passed


def test_line_items_check_skipped_without_items() -> None:
    assert check_line_items_total(ext(taxable_total=D("300.00"))) is None


@pytest.mark.parametrize(
    ("grand_total", "passed"),
    [
        ("1180.00", True),
        ("1181.00", True),  # off by exactly 1.00: allowed round-off
        ("1179.00", True),
        ("1181.01", False),  # off by 1.01
        ("1178.99", False),
    ],
)
def test_grand_total_tolerance_boundary(grand_total: str, passed: bool) -> None:
    r = check_grand_total(
        ext(
            taxable_total=D("1000.00"), cgst=D("90.00"), sgst=D("90.00"), grand_total=D(grand_total)
        )
    )
    assert r is not None and r.passed is passed


def test_grand_total_check_skipped_without_totals() -> None:
    assert check_grand_total(ext(taxable_total=D("1000.00"))) is None
