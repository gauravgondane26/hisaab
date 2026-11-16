import random
from decimal import Decimal

import pytest

from eval.generator.gstin import checksum_char
from eval.generator.invoice import FY_START, build_invoice

INVOICES = [build_invoice(random.Random(seed)) for seed in range(200)]


@pytest.mark.parametrize("inv", INVOICES[:50])
def test_totals_and_taxes_are_consistent(inv) -> None:
    t = inv.truth
    assert sum(i.taxable_value for i in t.line_items) == t.taxable_total
    for item in t.line_items:
        assert item.quantity * item.rate == item.taxable_value
    assert abs(t.taxable_total + t.cgst + t.sgst + t.igst - t.grand_total) <= Decimal("0.50")
    assert t.grand_total == t.grand_total.to_integral_value()
    if inv.intra_state:
        assert t.cgst == t.sgst and t.igst == 0
    else:
        assert t.cgst == 0 and t.sgst == 0 and t.igst > 0


def test_every_field_filled_and_gstins_valid() -> None:
    for inv in INVOICES:
        t = inv.truth
        assert all(v not in (None, "") for v in t.model_dump().values())
        assert 1 <= len(t.line_items) <= 10
        for gstin in (t.seller_gstin, t.buyer_gstin):
            assert checksum_char(gstin[:14]) == gstin[14]
        assert t.invoice_date >= FY_START


def test_mix_of_intra_and_inter_state() -> None:
    intra = sum(inv.intra_state for inv in INVOICES)
    assert 50 < intra < 150


def test_same_seed_same_invoice() -> None:
    assert build_invoice(random.Random(5)).truth == build_invoice(random.Random(5)).truth
