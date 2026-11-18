import json

import pytest

from hisaab_api.corrections import canonical_value

GSTIN = "27AAPFU0939F1ZV"  # checksum-valid


@pytest.mark.parametrize(
    ("field", "raw", "expected"),
    [
        ("grand_total", "₹1,23,456.5", "123456.50"),
        ("cgst", "0", "0.00"),
        ("invoice_date", "17 Dec 2025", "2025-12-17"),
        ("invoice_date", "2025-12-17", "2025-12-17"),
        ("seller_gstin", " 27aapfu 0939f1zv ", GSTIN),
        ("seller_name", "  Sharma   Traders ", "Sharma Traders"),
        ("invoice_number", "INV/25-26/0042", "INV/25-26/0042"),
        ("buyer_gstin", None, None),  # optional fields can be cleared
        ("igst", "   ", None),
        ("line_items", "[]", "[]"),
    ],
)
def test_stores_the_canonical_form(field: str, raw: str | None, expected: str | None) -> None:
    assert canonical_value(field, raw) == expected


def test_line_items_are_normalized_like_extraction() -> None:
    raw = json.dumps(
        [
            {
                "description": " Steel  rod ",
                "hsn_sac": " 7214 ",
                "quantity": 2,
                "rate": "1500.5",
                "taxable_value": 3001,
            }
        ]
    )
    assert json.loads(canonical_value("line_items", raw)) == [
        {
            "description": "Steel rod",
            "hsn_sac": "7214",
            "quantity": "2.00",
            "rate": "1500.50",
            "taxable_value": "3001.00",
        }
    ]


ITEM = {"description": "x", "hsn_sac": "1", "quantity": "1", "rate": "1", "taxable_value": "1"}


@pytest.mark.parametrize(
    ("field", "raw", "reason"),
    [
        ("grand_total", "abc", "not an amount"),
        ("grand_total", "Infinity", "not an amount"),
        ("cgst", "NaN", "not an amount"),
        ("cgst", "-5", "negative"),
        ("invoice_date", "31/02/2025", "not a recognised date"),
        ("seller_gstin", "27AAPFU0939F1ZW", "checksum"),
        ("buyer_gstin", "hello", "invalid GSTIN"),
        ("invoice_number", "   ", "required"),
        ("grand_total", None, "required"),
        ("line_items", None, "JSON array"),
        ("line_items", "not json", "JSON array"),
        ("line_items", '{"description": "x"}', "JSON array"),
        ("line_items", '[{"description": "x"}]', "JSON array"),
        ("line_items", json.dumps([{**ITEM, "colour": "red"}]), "JSON array"),
        ("line_items", json.dumps([{**ITEM, "rate": "Infinity"}]), "JSON array"),
        ("line_items", json.dumps([{**ITEM, "rate": "1e40"}]), "not an amount"),
    ],
)
def test_rejects_values_that_cannot_be_the_field(field: str, raw: str | None, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        canonical_value(field, raw)
