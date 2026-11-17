"""Versioned extraction prompts. Change the text, change the version: every attempt stores it."""

from hisaab_schemas.ocr import OCRResult

EXTRACT_PROMPT_VERSION = "extract-v1"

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


def extract_user_message(ocr: OCRResult, fields: tuple[str, ...] | None = None) -> str:
    pages = [f"--- page {p.number} ---\n{p.text}" for p in ocr.pages]
    message = "OCR text of the invoice:\n\n" + "\n\n".join(pages)
    if fields:
        message += "\n\nExtract only these fields: " + ", ".join(fields) + "."
    return message


def prompt_version(fields: tuple[str, ...] | None) -> str:
    """Subset requests append a field list to the user message, so they're versioned apart."""
    return EXTRACT_PROMPT_VERSION + ("+fields" if fields else "")
