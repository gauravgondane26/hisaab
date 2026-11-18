"""Versioned extraction prompts. Change the text, change the version: every attempt stores it."""

from hisaab_schemas.ocr import OCRResult

EXTRACT_PROMPT_VERSION = "extract-v1"
ESCALATE_PROMPT_VERSION = "extract-v1-escalate"

EXTRACT_SYSTEM = """\
You extract fields from Indian GST tax invoices. You receive OCR text of the invoice, which may \
contain recognition errors and loses table layout.

Rules:
- Copy every value as it is printed. Do not reformat dates, amounts or numbers, and do not \
compute values that are not printed, except: when a tax type (CGST, SGST, IGST) is not charged \
on the invoice, return "0" for it.
- The seller (supplier) issues the invoice; the buyer is the billed-to / recipient party.
- GSTINs are 15 characters. Copy them exactly, even if they look wrong.
- If a field is genuinely absent, return null. Never invent a value.
- List every line item in order.
"""

# Used for escalation: the strong tier re-reads only the flagged fields, told why each was
# flagged. Unlike EXTRACT_SYSTEM it does not say to copy GSTINs exactly when they look wrong.
ESCALATE_SYSTEM = """\
You extract fields from Indian GST tax invoices. You receive OCR text of the invoice, which may \
contain recognition errors and loses table layout. A first reading of this invoice was checked \
and some fields were flagged; you get each flagged field with what was read and why it was \
flagged. Re-read only those fields from the OCR text.

Rules:
- Copy values as printed. Do not reformat dates, amounts or numbers, and do not compute values \
that are not printed, except: when a tax type (CGST, SGST, IGST) is not charged on the invoice, \
return "0" for it.
- The seller (supplier) issues the invoice; the buyer is the billed-to / recipient party.
- A GSTIN is 15 characters: a 2-digit state code, a 10-character PAN (5 letters, 4 digits, 1 \
letter), one entity character, the letter Z, and a check character. OCR often confuses \
look-alike characters (O and 0, I and 1, S and 5, B and 8, Z and 2, G and 6). If a flagged \
GSTIN breaks this pattern or fails its checksum, return the reading of the printed characters \
that fits the pattern; if the text doesn't support one, copy it as printed.
- A flag says something may be wrong, not what is right: the first reading may still be correct.
- If a field is genuinely absent, return null. Never invent a value.
- List every line item in order.
"""


def extract_user_message(ocr: OCRResult, fields: tuple[str, ...] | None = None) -> str:
    message = _ocr_text(ocr)
    if fields:
        message += "\n\nExtract only these fields: " + ", ".join(fields) + "."
    return message


def escalate_user_message(ocr: OCRResult, notes: dict[str, str]) -> str:
    """OCR text plus one line per flagged field: what was read and why it was flagged."""
    flagged = "\n".join(f"- {field}: {note}" for field, note in notes.items())
    return _ocr_text(ocr) + "\n\nFlagged fields from the first reading:\n" + flagged


def _ocr_text(ocr: OCRResult) -> str:
    pages = [f"--- page {p.number} ---\n{p.text}" for p in ocr.pages]
    return "OCR text of the invoice:\n\n" + "\n\n".join(pages)


def prompt_version(fields: tuple[str, ...] | None, escalate: bool = False) -> str:
    """Subset requests append a field list to the user message, so they're versioned apart."""
    if escalate:
        return ESCALATE_PROMPT_VERSION
    return EXTRACT_PROMPT_VERSION + ("+fields" if fields else "")
