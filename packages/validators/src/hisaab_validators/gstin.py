"""GSTIN format and checksum (PLAN.md section 6, validator 1)."""

import re
import string

from hisaab_schemas import InvoiceExtraction
from hisaab_validators.result import ValidationResult

CHARSET = string.digits + string.ascii_uppercase  # a char's value is its index, 0-35
# 01-38 are states and union territories, 97 "other territory", 99 centre jurisdiction.
STATE_CODES = {f"{n:02d}" for n in range(1, 39)} | {"97", "99"}
PAN = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
GSTIN_FIELDS = ("seller_gstin", "buyer_gstin")


def checksum_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        product = CHARSET.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return CHARSET[(36 - total % 36) % 36]


def gstin_error(gstin: str) -> str | None:
    """None if `gstin` (already normalized) is valid, else what is wrong with it."""
    if len(gstin) != 15:
        return f"length is {len(gstin)}, expected 15"
    if gstin[:2] not in STATE_CODES:
        return f"unknown state code {gstin[:2]!r}"
    if not PAN.fullmatch(gstin[2:12]):
        return f"PAN part {gstin[2:12]!r} does not match AAAAA9999A"
    if gstin[12] not in CHARSET[1:]:
        return f"entity code {gstin[12]!r} must be 1-9 or A-Z"
    if gstin[13] != "Z":
        return f"14th character is {gstin[13]!r}, expected 'Z'"
    expected = checksum_char(gstin[:14])
    if gstin[14] != expected:
        return f"checksum is {gstin[14]!r}, expected {expected!r}"
    return None


def check_gstins(ext: InvoiceExtraction) -> list[ValidationResult]:
    results = []
    for field in GSTIN_FIELDS:
        value = getattr(ext, field)
        if not value:
            continue
        error = gstin_error(value)
        results.append(ValidationResult("gstin", error is None, error or "valid", (field,)))
    return results
