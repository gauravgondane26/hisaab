"""Totals (PLAN.md section 6, validator 3), with a 1.00 rupee round-off tolerance."""

from decimal import Decimal

from hisaab_schemas import InvoiceExtraction
from hisaab_validators.result import ValidationResult

TOLERANCE = Decimal("1.00")
ZERO = Decimal("0")


def check_line_items_total(ext: InvoiceExtraction) -> ValidationResult | None:
    if not ext.line_items or ext.taxable_total is None:
        return None
    items_sum = sum((i.taxable_value for i in ext.line_items), ZERO)
    diff = abs(items_sum - ext.taxable_total)
    passed = diff <= TOLERANCE
    reason = f"line items sum {items_sum} vs taxable total {ext.taxable_total} (diff {diff})"
    return ValidationResult("line_items_total", passed, reason, ("line_items", "taxable_total"))


def check_grand_total(ext: InvoiceExtraction) -> ValidationResult | None:
    if ext.taxable_total is None or ext.grand_total is None:
        return None
    taxes = sum((v for v in (ext.cgst, ext.sgst, ext.igst) if v is not None), ZERO)
    expected = ext.taxable_total + taxes
    diff = abs(expected - ext.grand_total)
    reason = f"taxable + taxes = {expected} vs grand total {ext.grand_total} (diff {diff})"
    return ValidationResult(
        "grand_total",
        diff <= TOLERANCE,
        reason,
        ("taxable_total", "cgst", "sgst", "igst", "grand_total"),
    )
