"""Pipeline steps. Pure of queue concerns so the eval runner can call them in memory later."""

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from hisaab_api.storage import ObjectStore
from hisaab_schemas import SCALAR_FIELDS, InvoiceExtraction
from hisaab_schemas.llm import LLMInvoice, as_full_invoice, subset_schema
from hisaab_schemas.ocr import OCRPage, OCRResult
from hisaab_validators import ValidationResult, run_all
from hisaab_worker.bbox import match_bboxes
from hisaab_worker.extraction import to_extraction
from hisaab_worker.llm import LLMClient, LLMResult
from hisaab_worker.ocr import OCREngine
from hisaab_worker.pages import render_pages, to_png
from hisaab_worker.prompts import EXTRACT_SYSTEM, extract_user_message


def page_key(document_id: uuid.UUID, number: int) -> str:
    return f"documents/{document_id}/pages/{number}.png"


def ocr_key(document_id: uuid.UUID) -> str:
    return f"documents/{document_id}/ocr.json"


def run_ocr(
    document_id: uuid.UUID,
    storage_key: str,
    content_type: str,
    store: ObjectStore,
    engine: OCREngine,
) -> OCRResult:
    """Render pages to PNG, store them, OCR each one, and store ocr.json last.

    Every object key is deterministic, so re-running after a crash overwrites instead of
    duplicating.
    """
    pages = []
    for number, image in enumerate(render_pages(store.get(storage_key), content_type), start=1):
        key = page_key(document_id, number)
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
    store.put(ocr_key(document_id), result.model_dump_json().encode(), "application/json")
    return result


@dataclass(frozen=True)
class ExtractionRun:
    llm: LLMResult[LLMInvoice]
    extraction: InvoiceExtraction
    normalization_errors: dict[str, str]
    gstin_repairs: dict[str, str]  # field -> value as read, before repair
    fields: tuple[str, ...]  # what was asked for: every field, or a subset (escalation)
    validation: list[ValidationResult]
    bboxes: dict[str, dict[str, Any] | None]

    def validator_passed(self) -> dict[str, bool]:
        """Per field: True if every validator touching it passed, False if any failed."""
        status: dict[str, bool] = {}
        for result in self.validation:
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
) -> ExtractionRun:
    """Call the tier's model on the OCR text, normalize, validate and locate the fields.

    With `fields`, the model is asked for only those (a strict subset schema plus a line in
    the prompt); the rest of the extraction stays empty. Without it, every field.
    """
    schema = subset_schema(fields) if fields else LLMInvoice
    result = llm.generate(
        tier, system=EXTRACT_SYSTEM, user=extract_user_message(ocr, fields), schema=schema
    )
    extraction, errors, repairs = to_extraction(
        as_full_invoice(result.output), gstin_repair=gstin_repair
    )
    return ExtractionRun(
        llm=result,
        extraction=extraction,
        normalization_errors=errors,
        gstin_repairs=repairs,
        fields=fields or (*SCALAR_FIELDS, "line_items"),
        validation=run_all(extraction, today=today),
        bboxes=match_bboxes(extraction, ocr),
    )
