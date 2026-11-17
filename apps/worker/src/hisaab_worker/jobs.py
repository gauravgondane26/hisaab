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
from hisaab_worker.prompts import prompt_version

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
        extract_tier(session, doc, "cheap", store, llm, ocr=ocr)  # no-op if already attempted
        doc.status = "extracted"  # same transaction as the attempt: both or neither
    session.commit()


def extract_tier(
    session: Session,
    doc: Document,
    tier: str,
    store: ObjectStore,
    llm: LLMClient,
    fields: tuple[str, ...] | None = None,
    ocr: OCRResult | None = None,
) -> ExtractionAttempt | None:
    """Run one tier on a document (optionally for some fields) and add its attempt to the
    session. Idempotent per (document, tier): if that attempt exists, nothing is called or
    written and None is returned. The caller commits.
    """
    exists = session.scalar(
        select(ExtractionAttempt.id).where(
            ExtractionAttempt.document_id == doc.id, ExtractionAttempt.tier == tier
        )
    )
    if exists is not None:
        return None
    ocr = ocr or OCRResult.model_validate_json(store.get(ocr_key(doc.id)))
    return _save_attempt(session, doc.id, tier, run_extraction(tier, ocr, llm, fields=fields))


def _save_attempt(
    session: Session, document_id: uuid.UUID, tier: str, run: ExtractionRun
) -> ExtractionAttempt:
    attempt = ExtractionAttempt(
        document_id=document_id,
        tier=tier,
        model=run.llm.model,
        prompt_version=prompt_version(
            None if set(run.fields) >= {*SCALAR_FIELDS, "line_items"} else run.fields
        ),
        cost_usd=run.cost_usd,  # both samples when model_signal needed a second one
        latency_ms=run.latency_ms,
        raw_output={
            "response": run.llm.raw,
            "usage": asdict(run.llm.usage),
            "normalization_errors": run.normalization_errors,
            "gstin_repairs": run.gstin_repairs,
            "fields": list(run.fields),
            "second_sample": None
            if run.second_llm is None
            else {"response": run.second_llm.raw, "usage": asdict(run.second_llm.usage)},
        },
    )
    session.add(attempt)
    session.flush()

    passed = run.validator_passed()
    for field in (f for f in SCALAR_FIELDS if f in run.fields):
        session.add(
            FieldValue(
                attempt_id=attempt.id,
                field_name=field,
                value=field_text(run.extraction, field),
                confidence=run.confidence[field],
                validator_passed=passed.get(field, True),  # no validator failed
                bbox=run.bboxes.get(field),
            )
        )
    if "line_items" in run.fields:
        items = [item.model_dump(mode="json") for item in run.extraction.line_items]
        session.add(
            FieldValue(
                attempt_id=attempt.id,
                field_name="line_items",
                value=json.dumps(items),
                confidence=run.confidence["line_items"],
                validator_passed=passed.get("line_items", True),
            )
        )
    return attempt
