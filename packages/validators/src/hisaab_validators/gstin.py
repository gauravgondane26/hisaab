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


# OCR look-alikes, by what a position expects. Conservative: only common confusions.
TO_DIGIT = {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "|": "1", "Z": "2", "S": "5",
            "G": "6", "B": "8"}  # fmt: skip
TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B", ")": "J", "|": "I"}
DIGIT_POSITIONS = {0, 1, 7, 8, 9, 10}
LETTER_POSITIONS = {2, 3, 4, 5, 6, 11}
CHECK_POSITION = 14


def _corrections(position: int, ch: str) -> set[str]:
    """Characters a position could really hold, given the OCR read `ch` (including `ch`
    itself when it is allowed there)."""
    if position in DIGIT_POSITIONS:
        return {ch} if ch.isdigit() else {TO_DIGIT[ch]} if ch in TO_DIGIT else set()
    if position in LETTER_POSITIONS:
        return {ch} if ch.isalpha() else {TO_LETTER[ch]} if ch in TO_LETTER else set()
    if position == 13:
        return {"Z"} if ch in ("Z", "2") else set()
    # Positions 12 (entity code) and 14 (check character) may be a digit or a letter.
    return ({ch} if ch.isalnum() else set()) | ({TO_DIGIT.get(ch), TO_LETTER.get(ch)} - {None})


def repair_gstin(gstin: str) -> str | None:
    """Fix OCR look-alike characters in a normalized GSTIN, with the checksum as the judge.

    Two kinds of correction:
    - forced: the character can't be in that position (a letter where a digit belongs, a
      symbol anywhere), so it's swapped for its look-alike;
    - speculative: the character fits but may be a look-alike (0 vs O). Allowed only at the
      check position, and only when a forced correction (or a stray 16th character) already
      shows OCR noise. Allowing speculative swaps everywhere repaired 1.5% of random
      corruptions into a *different* valid GSTIN; this rule keeps that near 0.1% while still
      fixing every misread seen in the W1D7 baseline.

    Among candidates passing the checksum, only those needing the fewest changes count, and a
    repair happens only if exactly one remains. Returns the input if it is already valid, the
    repair if there is exactly one, else None.
    """
    if gstin_error(gstin) is None:
        return gstin
    if len(gstin) == 15:
        bases = [gstin]
    elif len(gstin) == 16:
        bases = [gstin[:i] + gstin[i + 1 :] for i in range(16)]  # drop one stray character
    else:
        return None

    valid: dict[str, int] = {}  # candidate -> fewest changes that produced it
    for base in bases:
        dropped = len(gstin) - len(base)
        noisy = dropped > 0 or any(
            ch not in _corrections(i, ch) for i, ch in enumerate(base) if i != CHECK_POSITION
        )
        per_position = []
        for i, ch in enumerate(base):
            options = _corrections(i, ch)
            if ch in options and not (i == CHECK_POSITION and noisy):
                options = {ch}  # fits as read: no speculative swap here
            per_position.append(sorted(options))
        if any(not options for options in per_position):
            continue
        candidates = [""]
        for options in per_position:
            candidates = [c + o for c in candidates for o in options]
        for c in candidates:
            if gstin_error(c) is None:
                changes = dropped + sum(a != b for a, b in zip(c, base, strict=True))
                valid[c] = min(changes, valid.get(c, changes))
    if not valid:
        return None
    fewest = min(valid.values())
    best = [c for c, n in valid.items() if n == fewest]
    return best[0] if len(best) == 1 else None
