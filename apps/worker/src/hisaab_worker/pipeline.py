"""Pipeline steps. Pure of queue concerns so the eval runner can call them in memory."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from hisaab_api.settings import get_settings
from hisaab_api.storage import ObjectStore
from hisaab_schemas import SCALAR_FIELDS, InvoiceExtraction
from hisaab_schemas.llm import LLMInvoice, as_full_invoice, subset_schema
from hisaab_schemas.ocr import OCRPage, OCRResult
from hisaab_validators import ValidationResult, run_all
from hisaab_worker.bbox import match_bboxes
from hisaab_worker.confidence import ConfidenceConfig, Signals, load_config, score, signals
from hisaab_worker.extraction import to_extraction
from hisaab_worker.llm import LLMClient, LLMResult
from hisaab_worker.ocr import OCREngine
from hisaab_worker.pages import render_pages, to_png
from hisaab_worker.prompts import (
    ESCALATE_SYSTEM,
    EXTRACT_SYSTEM,
    escalate_user_message,
    extract_user_message,
    prompt_version,
)

ALL_FIELDS: tuple[str, ...] = (*SCALAR_FIELDS, "line_items")


def page_key(document_id: uuid.UUID, number: int, prefix: str = "documents") -> str:
    return f"{prefix}/{document_id}/pages/{number}.png"


def ocr_key(document_id: uuid.UUID, prefix: str = "documents") -> str:
    return f"{prefix}/{document_id}/ocr.json"


def run_ocr(
    document_id: uuid.UUID,
    storage_key: str,
    content_type: str,
    store: ObjectStore,
    engine: OCREngine,
    prefix: str = "documents",
) -> OCRResult:
    """Render pages to PNG, store them, OCR each one, and store ocr.json last.

    Every object key is deterministic, so re-running after a crash overwrites instead of
    duplicating. The eval passes another `prefix` so it never overwrites an upload's OCR.
    """
    pages = []
    for number, image in enumerate(render_pages(store.get(storage_key), content_type), start=1):
        key = page_key(document_id, number, prefix)
        store.put(key, to_png(image), "image/png")
        text, words = engine.read(image)
        pages.append(
            OCRPage(
                number=number,
                width=image.width,
                height=image.height,
                image_key=key,
                text=text,
                words=words,
            )
        )
    result = OCRResult(engine=engine.name, pages=pages)
    store.put(ocr_key(document_id, prefix), result.model_dump_json().encode(), "application/json")
    return result


@dataclass(frozen=True)
class ExtractionRun:
    llm: LLMResult[LLMInvoice]
    extraction: InvoiceExtraction
    normalization_errors: dict[str, str]
    gstin_repairs: dict[str, str]  # field -> value as read, before repair
    fields: tuple[str, ...]  # what was asked for: every field, or a subset (escalation)
    prompt_version: str
    validation: list[ValidationResult]
    bboxes: dict[str, dict[str, Any] | None]
    signals: dict[str, Signals]  # per requested field
    confidence: dict[str, Decimal]  # per requested field
    # A second answer to the same request, taken only to measure agreement (model_signal).
    second_llm: LLMResult[LLMInvoice] | None = None

    @property
    def cost_usd(self) -> Decimal:
        return self.llm.cost_usd + (self.second_llm.cost_usd if self.second_llm else 0)

    @property
    def latency_ms(self) -> int:
        return self.llm.latency_ms + (self.second_llm.latency_ms if self.second_llm else 0)

    def validator_passed(self) -> dict[str, bool]:
        return validator_status(self.validation)


def validator_status(validation: list[ValidationResult]) -> dict[str, bool]:
    """Per field: True if every validator touching it passed, False if any failed."""
    status: dict[str, bool] = {}
    for result in validation:
        for field in result.fields:
            status[field] = status.get(field, True) and result.passed
    return status


def run_extraction(
    tier: str,
    ocr: OCRResult,
    llm: LLMClient,
    today: date | None = None,
    gstin_repair: bool = True,
    fields: tuple[str, ...] | None = None,
    confidence: ConfidenceConfig | None = None,
    notes: dict[str, str] | None = None,
) -> ExtractionRun:
    """Call the tier's model on the OCR text, normalize, validate, locate and score the fields.

    With `fields`, the model is asked for only those (a strict subset schema plus a line in
    the prompt); the rest of the extraction stays empty. Without it, every field. With
    `notes` ({field: what was read and why it was flagged}), the model re-reads exactly those
    fields with the escalation prompt. If the confidence config asks for 2 samples for this
    tier, the same request is sent twice and the second answer is used only to measure
    agreement.
    """
    confidence = confidence or load_config(get_settings().confidence_path)
    if notes:
        fields = tuple(notes)
        system, user = ESCALATE_SYSTEM, escalate_user_message(ocr, notes)
    else:
        system, user = EXTRACT_SYSTEM, extract_user_message(ocr, fields)
    schema = subset_schema(fields) if fields else LLMInvoice
    samples = [
        llm.generate(tier, system=system, user=user, schema=schema)
        for _ in range(confidence.samples.get(tier, 1))
    ]
    extraction, errors, repairs = to_extraction(
        as_full_invoice(samples[0].output), gstin_repair=gstin_repair
    )
    second = None
    if len(samples) > 1:
        second, _, _ = to_extraction(as_full_invoice(samples[1].output), gstin_repair=gstin_repair)
    version = prompt_version(fields, escalate=bool(notes))
    fields = fields or ALL_FIELDS
    validation = run_all(extraction, today=today)
    bboxes = match_bboxes(extraction, ocr)
    sigs = signals(
        fields,
        extraction,
        second,
        validator_status(validation),
        bboxes,
        ocr,
        confidence.expected_fields,
    )
    return ExtractionRun(
        llm=samples[0],
        extraction=extraction,
        normalization_errors=errors,
        gstin_repairs=repairs,
        fields=fields,
        prompt_version=version,
        validation=validation,
        bboxes=bboxes,
        signals=sigs,
        confidence=score(sigs, confidence),
        second_llm=samples[1] if len(samples) > 1 else None,
    )
