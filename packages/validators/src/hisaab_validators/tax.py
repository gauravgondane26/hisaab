"""Tax consistency (PLAN.md section 6, validator 2)."""

from decimal import Decimal

from hisaab_schemas import InvoiceExtraction
from hisaab_validators.result import ValidationResult

ZERO = Decimal("0")
FIELDS = ("seller_gstin", "buyer_gstin", "cgst", "sgst", "igst")


def check_tax_consistency(ext: InvoiceExtraction) -> ValidationResult | None:
    """Same state: CGST == SGST and no IGST. Different states: IGST only.

    Skipped (None) unless both GSTINs start with a two-digit state code.
    """
    seller, buyer = ext.seller_gstin or "", ext.buyer_gstin or ""
    if not (seller[:2].isdigit() and buyer[:2].isdigit()):
        return None
    cgst, sgst, igst = (v if v is not None else ZERO for v in (ext.cgst, ext.sgst, ext.igst))

    if seller[:2] == buyer[:2]:
        if cgst != sgst:
            return _fail(f"intra-state but CGST {cgst} != SGST {sgst}")
        if igst != ZERO:
            return _fail(f"intra-state but IGST is {igst}")
        return ValidationResult("tax_consistency", True, "intra-state CGST = SGST", FIELDS)

    if cgst != ZERO or sgst != ZERO:
        return _fail(f"inter-state but CGST {cgst} / SGST {sgst} present")
    return ValidationResult("tax_consistency", True, "inter-state IGST only", FIELDS)


def _fail(reason: str) -> ValidationResult:
    return ValidationResult("tax_consistency", False, reason, FIELDS)
