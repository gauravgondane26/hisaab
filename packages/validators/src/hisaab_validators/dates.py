"""Dates (PLAN.md section 6, validator 4).

The schema's `date` type guarantees a valid calendar date; this checks it is not in the future.
"""

from datetime import date

from hisaab_schemas import InvoiceExtraction
from hisaab_validators.result import ValidationResult


def check_invoice_date(ext: InvoiceExtraction, today: date) -> ValidationResult | None:
    if ext.invoice_date is None:
        return None
    passed = ext.invoice_date <= today
    reason = "not in the future" if passed else f"{ext.invoice_date} is after {today}"
    return ValidationResult("invoice_date", passed, reason, ("invoice_date",))
