"""Required fields (PLAN.md section 6, validator 5)."""

from hisaab_schemas import InvoiceExtraction
from hisaab_validators.result import ValidationResult

REQUIRED_FIELDS = ("invoice_number", "invoice_date", "seller_gstin", "grand_total")


def check_required(ext: InvoiceExtraction) -> list[ValidationResult]:
    results = []
    for field in REQUIRED_FIELDS:
        value = getattr(ext, field)
        present = value is not None and str(value).strip() != ""
        reason = "present" if present else "missing or empty"
        results.append(ValidationResult("required", present, reason, (field,)))
    return results
