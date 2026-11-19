"""Per-field confidence (PLAN.md section 7): a weighted sum of three signals in [0, 1].

- validator_signal: 1 if every validator touching the field passed (or none touches it), else 0.
  A missing value in one of the config's `expected_fields` counts as failed (decision 012).
- ocr_agreement: the mean Tesseract confidence (0-1) of the OCR words the value was found in
  (same matching as the bboxes), 0 if not found (decision 012). Zero tax amounts count as found
  with 1: invoices usually leave the unused tax regime unprinted.
- model_signal: 1 if a second sample from the same tier gave the same value, 0 if not, and 0.5
  when only one sample was taken (decision 006).
"""

from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from hisaab_schemas import InvoiceExtraction
from hisaab_schemas.ocr import OCRResult
from hisaab_validators.normalize import normalize_name
from hisaab_worker.bbox import MAX_AMOUNT_WINDOW, canon
from hisaab_worker.extraction import NAME_FIELDS, field_text

TAX_FIELDS = ("cgst", "sgst", "igst")
PLACES = Decimal("0.0001")


@dataclass(frozen=True)
class ConfidenceConfig:
    validator: Decimal
    ocr: Decimal
    model: Decimal
    samples: dict[str, int]
    expected_fields: tuple[str, ...] = ()

    @classmethod
    def load(cls, path: str | Path) -> "ConfidenceConfig":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        w = {k: Decimal(str(v)) for k, v in data["weights"].items()}
        if sum(w.values()) != 1:
            raise ValueError(f"confidence weights must sum to 1, got {sum(w.values())}")
        samples = {tier: int(n) for tier, n in data["samples"].items()}
        if any(n not in (1, 2) for n in samples.values()):
            raise ValueError(f"samples per tier must be 1 or 2, got {samples}")
        expected = tuple(data.get("expected_fields", ()))
        return cls(w["validator"], w["ocr"], w["model"], samples, expected)


@lru_cache
def load_config(path: str) -> ConfidenceConfig:
    return ConfidenceConfig.load(path)


@dataclass(frozen=True)
class Signals:
    """The three signals behind one field's confidence, each in [0, 1]."""

    validator: Decimal
    ocr: Decimal
    model: Decimal

    def total(self, config: ConfidenceConfig) -> Decimal:
        weighted = (
            config.validator * self.validator + config.ocr * self.ocr + config.model * self.model
        )
        return weighted.quantize(PLACES)


def signals(
    fields: tuple[str, ...],
    extraction: InvoiceExtraction,
    second: InvoiceExtraction | None,
    passed: dict[str, bool],
    bboxes: dict[str, dict[str, Any] | None],
    ocr: OCRResult,
    expected_fields: tuple[str, ...] = (),
) -> dict[str, Signals]:
    """Signals for each requested field (scalars and `line_items`)."""
    out = {}
    for field in fields:
        missing = field in expected_fields and getattr(extraction, field) is None
        validator = Decimal(1) if passed.get(field, True) and not missing else Decimal(0)
        if field == "line_items":
            ocr_signal = _items_in_ocr(extraction, ocr)
        else:
            ocr_signal = _scalar_in_ocr(field, extraction, bboxes)
        model = Decimal("0.5") if second is None else _agree(field, extraction, second)
        out[field] = Signals(validator, ocr_signal, model)
    return out


def score(sigs: dict[str, Signals], config: ConfidenceConfig) -> dict[str, Decimal]:
    """Confidence per field, 4 decimal places."""
    return {field: s.total(config) for field, s in sigs.items()}


def _scalar_in_ocr(field: str, ext: InvoiceExtraction, bboxes: dict) -> Decimal:
    value = getattr(ext, field)
    if field in TAX_FIELDS and value == 0:
        return Decimal(1)
    box = bboxes.get(field)
    return Decimal(0) if box is None else (Decimal(str(box["conf"])) / 100).quantize(PLACES)


def _items_in_ocr(ext: InvoiceExtraction, ocr: OCRResult) -> Decimal:
    """1 if there are line items and every item's taxable value appears in the OCR words."""
    if not ext.line_items:
        return Decimal(0)
    amounts = set()
    for page in ocr.pages:
        texts = [w.text for w in page.words]
        for i in range(len(texts)):
            for n in range(1, min(MAX_AMOUNT_WINDOW, len(texts) - i) + 1):
                amount = canon("taxable_total", " ".join(texts[i : i + n]))
                if amount is not None:
                    amounts.add(amount)
    found = all(f"{item.taxable_value:.2f}" in amounts for item in ext.line_items)
    return Decimal(1) if found else Decimal(0)


def _agree(field: str, a: InvoiceExtraction, b: InvoiceExtraction) -> Decimal:
    if field == "line_items":
        same = _items_key(a) == _items_key(b)
    elif field in NAME_FIELDS:
        x, y = field_text(a, field), field_text(b, field)
        same = x == y if x is None or y is None else normalize_name(x) == normalize_name(y)
    else:
        same = field_text(a, field) == field_text(b, field)
    return Decimal(1) if same else Decimal(0)


def _items_key(ext: InvoiceExtraction) -> list[tuple[Decimal, Decimal]]:
    return [(item.quantity, item.taxable_value) for item in ext.line_items]
