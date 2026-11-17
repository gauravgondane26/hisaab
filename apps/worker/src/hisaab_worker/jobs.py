"""RQ job entry points. Jobs are keyed on (document_id, tier) and safe to retry or kill."""

import json
import logging
import uuid
from dataclasses import asdict
from functools import lru_cache

from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.db import get_engine
from hisaab_api.models import Document, ExtractionAttempt, FieldValue
from hisaab_api.settings import get_settings
from hisaab_api.storage import ObjectStore, get_store
from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.ocr import OCRResult
from hisaab_worker.extraction import field_text
from hisaab_worker.llm import LLMClient, build_llm_client
from hisaab_worker.ocr import OCREngine, TesseractEngine
from hisaab_worker.pipeline import ExtractionRun, ocr_key, run_extraction, run_ocr
from hisaab_worker.prompts import EXTRACT_PROMPT_VERSION

log = logging.getLogger(__name__)


@lru_cache
def get_ocr_engine() -> OCREngine:
    return TesseractEngine()


@lru_cache
def get_llm_client() -> LLMClient:
    settings = get_settings()
    return build_llm_client(settings, Redis.from_url(settings.redis_url))


def process_document(document_id: str) -> None:
    """The cheap-tier job enqueued by POST /documents: OCR, then cheap-tier extraction."""
    with Session(get_engine()) as session:
        process(uuid.UUID(document_id), session, get_store(), get_ocr_engine(), get_llm_client())


def _lock(session: Session, document_id: uuid.UUID) -> Document | None:
    # skip_locked: if another worker holds the row, this duplicate job is a no-op.
    return session.scalars(
        select(Document).where(Document.id == document_id).with_for_update(skip_locked=True)
    ).first()


def process(
    document_id: uuid.UUID,
    session: Session,
    store: ObjectStore,
    engine: OCREngine,
    llm: LLMClient,
) -> None:
    """Advance a document as far as it can go. Each step commits, so a retry resumes after it."""
    doc = _lock(session, document_id)
    if doc is None:
        log.info("document %s missing or already being processed; skipping", document_id)
        session.rollback()
        return

    ocr: OCRResult | None = None
    if doc.status == "uploaded":
        ocr = run_ocr(doc.id, doc.storage_key, doc.content_type, store, engine)
        doc.status = "ocr_done"
        session.commit()  # OCR is never redone, even if extraction fails below
        doc = _lock(session, document_id)
        if doc is None:
            return

    if doc.status == "ocr_done":
        already = session.scalar(
            select(ExtractionAttempt.id).where(
                ExtractionAttempt.document_id == doc.id, ExtractionAttempt.tier == "cheap"
            )
        )
        if already is None:
            ocr = ocr or OCRResult.model_validate_json(store.get(ocr_key(doc.id)))
            _save_attempt(session, doc.id, "cheap", run_extraction("cheap", ocr, llm))
        doc.status = "extracted"  # same transaction as the attempt: both or neither
    session.commit()


def _save_attempt(session: Session, document_id: uuid.UUID, tier: str, run: ExtractionRun) -> None:
    attempt = ExtractionAttempt(
        document_id=document_id,
        tier=tier,
        model=run.llm.model,
        prompt_version=EXTRACT_PROMPT_VERSION,
        cost_usd=run.llm.cost_usd,
        latency_ms=run.llm.latency_ms,
        raw_output={
            "response": run.llm.raw,
            "usage": asdict(run.llm.usage),
            "normalization_errors": run.normalization_errors,
            "gstin_repairs": run.gstin_repairs,
        },
    )
    session.add(attempt)
    session.flush()

    passed = run.validator_passed()
    for field in SCALAR_FIELDS:
        session.add(
            FieldValue(
                attempt_id=attempt.id,
                field_name=field,
                value=field_text(run.extraction, field),
                validator_passed=passed.get(field),
                bbox=run.bboxes.get(field),
            )
        )
    items = [item.model_dump(mode="json") for item in run.extraction.line_items]
    session.add(
        FieldValue(
            attempt_id=attempt.id,
            field_name="line_items",
            value=json.dumps(items),
            validator_passed=passed.get("line_items"),
        )
    )
