"""Deterministic invoice validators (PLAN.md section 6). Pure functions, no I/O."""

from datetime import date

from hisaab_schemas import InvoiceExtraction
from hisaab_validators.dates import check_invoice_date
from hisaab_validators.gstin import check_gstins
from hisaab_validators.required import check_required
from hisaab_validators.result import ValidationResult
from hisaab_validators.tax import check_tax_consistency
from hisaab_validators.totals import check_grand_total, check_line_items_total

__all__ = ["ValidationResult", "run_all"]


def run_all(ext: InvoiceExtraction, today: date | None = None) -> list[ValidationResult]:
    """Run every validator. Validators that don't apply (missing inputs) return no result."""
    today = today or date.today()
    optional = [
        check_tax_consistency(ext),
        check_line_items_total(ext),
        check_grand_total(ext),
        check_invoice_date(ext, today),
    ]
    return [
        *check_required(ext),
        *check_gstins(ext),
        *(r for r in optional if r is not None),
    ]
