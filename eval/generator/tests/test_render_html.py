import random
from decimal import Decimal

import pytest

from eval.generator.invoice import build_invoice
from eval.generator.render import LAYOUTS, indian_grouping, render_html, western_grouping


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("0", "0.00"),
        ("999.5", "999.50"),
        ("1000", "1,000.00"),
        ("123456.78", "1,23,456.78"),
        ("12345678.9", "1,23,45,678.90"),
        ("-1500", "-1,500.00"),
    ],
)
def test_indian_grouping(amount: str, expected: str) -> None:
    assert indian_grouping(Decimal(amount)) == expected


def test_western_grouping() -> None:
    assert western_grouping(Decimal("12345678.9")) == "12,345,678.90"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_layout_shows_every_ground_truth_value(layout: str) -> None:
    inv = build_invoice(random.Random(3))
    html = render_html(inv, layout)
    t = inv.truth
    for value in (t.invoice_number, t.seller_gstin, t.buyer_gstin):
        assert value in html
    for item in t.line_items:
        assert item.hsn_sac in html
    # Names may contain '&', which is HTML-escaped.
    assert t.seller_name.replace("&", "&amp;") in html


def test_layouts_format_dates_differently() -> None:
    inv = build_invoice(random.Random(3))
    d = inv.truth.invoice_date
    assert d.strftime("%d/%m/%Y") in render_html(inv, "classic")
    assert d.strftime("%d-%m-%Y") in render_html(inv, "modern")
    assert d.strftime("%d %b %Y") in render_html(inv, "compact")
