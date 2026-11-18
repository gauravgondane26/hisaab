"""Turn the model's as-printed strings into a typed InvoiceExtraction, field by field."""

from hisaab_schemas import InvoiceExtraction, LineItem
from hisaab_schemas.llm import LLMInvoice
from hisaab_validators.gstin import GSTIN_FIELDS, gstin_error, repair_gstin
from hisaab_validators.normalize import normalize_amount, normalize_date, normalize_gstin

AMOUNT_FIELDS = ("taxable_total", "cgst", "sgst", "igst", "grand_total")
TEXT_FIELDS = ("invoice_number", "seller_name", "buyer_name")
NAME_FIELDS = ("seller_name", "buyer_name")  # compared case- and space-insensitively


def to_extraction(
    llm: LLMInvoice, gstin_repair: bool = True
) -> tuple[InvoiceExtraction, dict[str, str], dict[str, str]]:
    """Normalize each field; a value that can't be normalized becomes None and is reported.

    With `gstin_repair`, an invalid GSTIN is corrected when its OCR look-alike characters
    have exactly one checksum-valid fix (see `repair_gstin`). Returns the extraction, the
    normalization errors, and the repairs made ({field: value before repair}).
    """
    values: dict = {}
    errors: dict[str, str] = {}
    repairs: dict[str, str] = {}

    def attempt(field: str, raw: str | None, fn) -> None:
        if raw is None or not raw.strip():
            values[field] = None
            return
        try:
            values[field] = fn(raw)
        except ValueError as exc:
            values[field] = None
            errors[field] = str(exc)

    for field in TEXT_FIELDS:
        attempt(field, getattr(llm, field), lambda v: " ".join(v.split()))
    for field in GSTIN_FIELDS:
        attempt(field, getattr(llm, field), normalize_gstin)
    for field in AMOUNT_FIELDS:
        attempt(field, getattr(llm, field), normalize_amount)
    attempt("invoice_date", llm.invoice_date, normalize_date)

    if gstin_repair:
        for field in GSTIN_FIELDS:
            value = values.get(field)
            if value and gstin_error(value):
                fixed = repair_gstin(value)
                if fixed is not None:
                    repairs[field] = value
                    values[field] = fixed

    items = []
    for i, item in enumerate(llm.line_items):
        try:
            items.append(
                LineItem(
                    description=" ".join(item.description.split()),
                    hsn_sac=(item.hsn_sac or "").strip(),
                    quantity=normalize_amount(item.quantity or ""),
                    rate=normalize_amount(item.rate or ""),
                    taxable_value=normalize_amount(item.taxable_value or ""),
                )
            )
        except ValueError as exc:
            errors[f"line_items[{i}]"] = str(exc)
    return InvoiceExtraction(**values, line_items=items), errors, repairs


def field_text(ext: InvoiceExtraction, field: str) -> str | None:
    """Canonical string stored in field_values.value (amounts to 2 places, ISO dates)."""
    value = getattr(ext, field)
    if value is None:
        return None
    if field in AMOUNT_FIELDS:
        return f"{value:.2f}"
    if field == "invoice_date":
        return value.isoformat()
    return str(value)
