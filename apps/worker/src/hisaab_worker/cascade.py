"""Cascade router (PLAN.md section 7, steps 4 and 5). Pure: the worker and the eval share it.

1. `escalation_notes`: which cheap-tier fields go to the strong tier, and why.
2. `route`: merge the strong answers in, re-validate, and decide per field which tier's value
   is accepted and whether a human still needs to review it.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from hisaab_schemas import InvoiceExtraction
from hisaab_schemas.ocr import OCRResult
from hisaab_validators import ValidationResult, run_all
from hisaab_worker.bbox import match_bboxes
from hisaab_worker.confidence import ConfidenceConfig, Signals, score, signals
from hisaab_worker.extraction import field_text
from hisaab_worker.pipeline import ALL_FIELDS, validator_status


def escalation_notes(
    extraction: InvoiceExtraction,
    validation: list[ValidationResult],
    sigs: dict[str, Signals],
    confidence: dict[str, Decimal],
    threshold: Decimal,
) -> dict[str, str]:
    """{field: what was read and why it was flagged}, for every field that escalates.

    A field escalates if a validator touching it failed (a cross-field validator lists every
    field it checked, so all of them escalate together) or its confidence is below the
    threshold. Fields come out in schema order, so the escalation prompt is deterministic.
    """
    reasons: dict[str, list[str]] = {}
    for result in validation:
        if not result.passed:
            for field in result.fields:
                reasons.setdefault(field, []).append(f"{result.name} check failed: {result.reason}")
    for field, value in confidence.items():
        if value < threshold:
            s = sigs[field]
            why = []
            if s.ocr == 0:
                why.append("value not found in the OCR text")
            if s.model == 0:
                why.append("two readings disagreed")
            if why or field not in reasons:
                reasons.setdefault(field, []).extend(why or [f"low confidence {value}"])
    return {
        field: f"read as {_as_read(extraction, field)}; " + "; ".join(reasons[field])
        for field in ALL_FIELDS
        if field in reasons
    }


def _as_read(ext: InvoiceExtraction, field: str) -> str:
    if field == "line_items":
        total = sum(item.taxable_value for item in ext.line_items)
        return f"{len(ext.line_items)} items with taxable values summing to {total:.2f}"
    value = field_text(ext, field)
    return "null" if value is None else f'"{value}"'


@dataclass(frozen=True)
class Routed:
    extraction: InvoiceExtraction  # the merged result
    accepted_from: dict[str, str]  # field -> "cheap" or "strong"
    confidence: dict[str, Decimal]
    needs_review: dict[str, bool]
    signals: dict[str, Signals]  # escalated fields only, as re-scored on the merged result

    @property
    def status(self) -> str:
        return "needs_review" if any(self.needs_review.values()) else "done"


def route(
    cheap: InvoiceExtraction,
    cheap_confidence: dict[str, Decimal],
    strong: InvoiceExtraction | None,
    escalated: tuple[str, ...],
    ocr: OCRResult,
    threshold: Decimal,
    config: ConfidenceConfig,
    today: date | None = None,
) -> Routed:
    """Take the strong tier's value for each escalated field and the cheap one otherwise.

    The merged result is validated again. Escalated fields are re-scored on it (the strong
    tier answers once, so model_signal is 0.5); cheap fields keep their score. A field needs
    review if its confidence is below the threshold or a validator touching it still fails.
    """
    merged = cheap.model_copy(
        update={field: getattr(strong, field) for field in escalated} if strong else {}
    )
    passed = validator_status(run_all(merged, today=today))
    sigs = signals(
        escalated, merged, None, passed, match_bboxes(merged, ocr), ocr, config.expected_fields
    )
    confidence = {**cheap_confidence, **score(sigs, config)}
    return Routed(
        extraction=merged,
        accepted_from={f: "strong" if f in escalated else "cheap" for f in ALL_FIELDS},
        confidence=confidence,
        needs_review={f: confidence[f] < threshold or not passed.get(f, True) for f in ALL_FIELDS},
        signals=sigs,
    )
