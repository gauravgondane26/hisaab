"""Map each extracted value back to the OCR words it came from, for the review UI overlay."""

import re
from typing import Any

from hisaab_schemas import SCALAR_FIELDS, InvoiceExtraction
from hisaab_schemas.ocr import OCRResult
from hisaab_validators.normalize import normalize_amount, normalize_date
from hisaab_worker.extraction import AMOUNT_FIELDS, GSTIN_FIELDS, field_text

# A repaired GSTIN no longer matches the OCR text character for character, so GSTINs are
# compared with look-alikes folded together.
LOOKALIKES = str.maketrans("oqdilzsgb|", "0001125681")
MAX_WINDOW = 8  # longest run of OCR words one value may span (e.g. a long company name)
MAX_AMOUNT_WINDOW = 3  # an amount spans at most a few words, e.g. "₹ 4,35,451.10"


def canon(field: str, text: str) -> str | None:
    """`text` in the field's comparison form (the eval's normalization), or None."""
    try:
        if field in AMOUNT_FIELDS:
            return f"{normalize_amount(text):.2f}"
        if field == "invoice_date":
            return normalize_date(text).isoformat()
    except ValueError:
        return None
    text = re.sub(r"[^0-9a-z|)]", "", text.casefold())
    if field in GSTIN_FIELDS:
        text = text.replace(")", "j").translate(LOOKALIKES)
    return re.sub(r"[^0-9a-z]", "", text) or None


def match_bboxes(ext: InvoiceExtraction, ocr: OCRResult) -> dict[str, dict[str, Any] | None]:
    """For each scalar field, the union box of the first run of OCR words equal to its value,
    with those words' mean Tesseract confidence (`conf`, 0-100).

    Values are compared after the same normalization as the eval. Words already claimed by an
    earlier field are skipped, so equal CGST and SGST amounts land on their own rows.
    """
    used: set[tuple[int, int]] = set()  # (page number, word index)
    boxes: dict[str, dict[str, Any] | None] = {}
    for field in SCALAR_FIELDS:
        value = field_text(ext, field)
        target = canon(field, value) if value is not None else None
        boxes[field] = _find(field, target, ocr, used) if target else None
    return boxes


def _find(field: str, target: str, ocr: OCRResult, used: set) -> dict[str, Any] | None:
    for page in ocr.pages:
        words = page.words
        for i in range(len(words)):
            for n in range(1, min(MAX_WINDOW, len(words) - i) + 1):
                if any((page.number, j) in used for j in range(i, i + n)):
                    break  # longer runs from i would overlap the claimed word too
                run = words[i : i + n]
                if canon(field, " ".join(w.text for w in run)) == target:
                    used.update((page.number, j) for j in range(i, i + n))
                    return {
                        "page": page.number,
                        "x0": min(w.bbox[0] for w in run),
                        "y0": min(w.bbox[1] for w in run),
                        "x1": max(w.bbox[2] for w in run),
                        "y1": max(w.bbox[3] for w in run),
                        "conf": round(
                            sum(max(w.conf, 0) for w in run) / len(run), 1
                        ),  # -1: no score
                    }
    return None
