"""RQ job entry points. Jobs are keyed on (document_id, tier) and safe to retry or kill."""

import json
import logging
import time
import uuid
from contextlib import AbstractContextManager
from dataclasses import asdict
from decimal import Decimal
from functools import lru_cache

from redis import Redis
from redis import exceptions as redis_errors
from rq import Retry, get_current_job
from rq.job import Job
from rq.timeouts import JobTimeoutException
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from hisaab_api import storage
from hisaab_api.db import get_engine
from hisaab_api.logs import log_context
from hisaab_api.models import PIPELINE_STEPS, Document, ExtractionAttempt, FieldValue, FinalField
from hisaab_api.settings import get_settings
from hisaab_api.storage import ObjectStore, get_store
from hisaab_schemas import SCALAR_FIELDS, InvoiceExtraction
from hisaab_schemas.ocr import OCRResult
from hisaab_validators import run_all
from hisaab_worker.cascade import escalation_notes, route
from hisaab_worker.confidence import Signals, load_config
from hisaab_worker.extraction import field_text
from hisaab_worker.llm import LLMClient, TransientLLMError, build_llm_client
from hisaab_worker.ocr import OCREngine, TesseractEngine
from hisaab_worker.pages import UnusableDocument
from hisaab_worker.pipeline import ALL_FIELDS, ExtractionRun, ocr_key, run_extraction, run_ocr

log = logging.getLogger(__name__)

REASON_MAX_CHARS = 1000  # provider error bodies can be long; the UI shows the start

# Errors that may pass if the job tries again later (decision 018): the model provider
# unreachable, rate-limited or failing (after its SDK's own retries), a lost connection to
# object storage, Postgres or Redis, or a job that ran past RQ's timeout. Anything else fails
# the document at once: a bad PDF, a refusal or the spend cap won't change in five minutes.
TRANSIENT_ERRORS = (
    TransientLLMError,
    *storage.TRANSIENT_ERRORS,
    OperationalError,
    redis_errors.ConnectionError,
    redis_errors.TimeoutError,
    JobTimeoutException,
)
# Seconds to wait before each retry of a transient error; one retry per entry.
BACKOFF_S = (30, 120, 300)


@lru_cache
def get_ocr_engine() -> OCREngine:
    return TesseractEngine()


@lru_cache
def get_llm_client() -> LLMClient:
    settings = get_settings()
    return build_llm_client(settings, Redis.from_url(settings.redis_url))


def process_document(document_id: str) -> Retry | None:
    """The job enqueued by POST /documents: OCR, cheap tier, then the cascade."""
    job = get_current_job()
    retries = (job.number_of_retries or 0) if job else 0
    with job_log_context(job), Session(get_engine()) as session:
        return run_job(
            uuid.UUID(document_id),
            session,
            get_store(),
            get_ocr_engine(),
            get_llm_client(),
            retries=retries,
        )


def job_log_context(job: Job | None) -> AbstractContextManager[None]:
    """What a documents job's log lines carry: the request that queued it, its document and its
    tier (the RQ job id is "<document_id>_<tier>"). Each step adds its name."""
    if job is None:
        return log_context()
    document_id, _, tier = job.id.rpartition("_")
    return log_context(request_id=job.meta.get("request_id"), document_id=document_id, tier=tier)


def run_job(
    document_id: uuid.UUID,
    session: Session,
    store: ObjectStore,
    engine: OCREngine,
    llm: LLMClient,
    retries: int = 0,
) -> Retry | None:
    """process() as a queue job. A transient error with retries left returns a Retry, which
    RQ schedules after the next BACKOFF_S wait; any other error, or a transient one on the
    last try, marks the document failed with the step and the reason instead of leaving it
    at its last status with only the queue knowing why. `retries` is how many retries this
    job already had (RQ's number_of_retries)."""
    with log_context(document_id=document_id):
        try:
            process(document_id, session, store, engine, llm)
        except Exception as exc:
            session.rollback()  # the failing step's writes; earlier steps are committed
            reason = f"{type(exc).__name__}: {exc}"
            if isinstance(exc, TRANSIENT_ERRORS):
                if retries < len(BACKOFF_S):
                    retry = {"retry": retries + 1, "of": len(BACKOFF_S), "in_s": BACKOFF_S[retries]}
                    log.warning(
                        "transient error, retrying", extra={"fields": {"error": reason, **retry}}
                    )
                    return Retry(max=len(BACKOFF_S), interval=list(BACKOFF_S))
                reason = f"after {retries + 1} tries: {reason}"
            with log_context(step=fail(session, document_id, reason)):
                log.exception("document failed", extra={"fields": {"reason": reason}})
    return None


def fail(session: Session, document_id: uuid.UUID, reason: str) -> str | None:
    """Mark a document failed at the step its status says was running, and return that step.
    Steps already done stay done, so a retry from that step redoes only what failed."""
    doc = _lock(session, document_id)
    if doc is None or doc.status not in PIPELINE_STEPS:  # gone, held elsewhere, or settled
        session.rollback()
        return None
    step = doc.failed_step = PIPELINE_STEPS[doc.status]
    doc.failure_reason = reason[:REASON_MAX_CHARS]
    doc.status = "failed"
    session.commit()
    return step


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
        log.info("document missing or already being processed; skipping")
        session.rollback()
        return

    ocr: OCRResult | None = None
    if doc.status == "uploaded":
        with log_context(step="ocr"):
            start = time.perf_counter()
            ocr = run_ocr(doc.id, doc.storage_key, doc.content_type, store, engine)
            if not ocr.text.strip():  # nothing for a model to read; pages stay viewable
                raise UnusableDocument("no text found on any page (blank, or too faint to read)")
            doc.status = "ocr_done"
            session.commit()  # OCR is never redone, even if extraction fails below
            log.info("ocr done", extra={"fields": {"pages": len(ocr.pages), "ms": _ms(start)}})
        doc = _lock(session, document_id)
        if doc is None:
            return

    if doc.status == "ocr_done":
        with log_context(step="extract"):
            extract_tier(session, doc, "cheap", store, llm, ocr=ocr)  # no-op if attempted
            doc.status = "extracted"  # same transaction as the attempt: both or neither
            session.commit()
        doc = _lock(session, document_id)
        if doc is None:
            return

    if doc.status == "extracted":
        with log_context(step="cascade"):
            cascade(session, doc, store, llm, ocr=ocr)  # sets status done or needs_review
    session.commit()


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


def cascade(
    session: Session,
    doc: Document,
    store: ObjectStore,
    llm: LLMClient,
    ocr: OCRResult | None = None,
) -> None:
    """Escalate flagged cheap fields to the strong tier, then write final_fields and status.

    Works from the stored cheap attempt, not memory, so a retry after a crash sees exactly
    what the first try saw. The strong attempt, final_fields and the status change share one
    transaction (the caller commits): a kill mid-call leaves the document `extracted`.
    """
    settings = get_settings()
    config = load_config(settings.confidence_path)
    threshold = settings.escalation_threshold
    ocr = ocr or OCRResult.model_validate_json(store.get(ocr_key(doc.id)))

    cheap, cheap_confidence, cheap_signals = load_attempt(session, _attempt(session, doc, "cheap"))
    notes = escalation_notes(cheap, run_all(cheap), cheap_signals, cheap_confidence, threshold)
    strong, escalated = None, ()
    if notes:
        # None if a strong attempt already exists (a retry): then load the stored one.
        attempt = extract_tier(
            session, doc, "strong", store, llm, ocr=ocr, notes=notes
        ) or _attempt(session, doc, "strong")
        strong = load_attempt(session, attempt)[0]
        escalated = tuple(attempt.raw_output["fields"])  # what was actually asked

    routed = route(cheap, cheap_confidence, strong, escalated, ocr, threshold, config)
    for field in ALL_FIELDS:
        session.add(
            FinalField(
                document_id=doc.id,
                field_name=field,
                value=_stored_value(routed.extraction, field),
                accepted_from_tier=routed.accepted_from[field],
                needs_review=routed.needs_review[field],
            )
        )
    doc.status = routed.status
    to_review = sum(routed.needs_review.values())
    log.info(
        "routed",
        extra={
            "fields": {"status": routed.status, "escalated": len(escalated), "to_review": to_review}
        },
    )


def _attempt(session: Session, doc: Document, tier: str) -> ExtractionAttempt:
    return session.scalars(
        select(ExtractionAttempt).where(
            ExtractionAttempt.document_id == doc.id, ExtractionAttempt.tier == tier
        )
    ).one()


def load_attempt(
    session: Session, attempt: ExtractionAttempt
) -> tuple[InvoiceExtraction, dict[str, Decimal], dict[str, Signals]]:
    """Rebuild an attempt's extraction, confidences and signals from its stored rows."""
    rows = session.scalars(select(FieldValue).where(FieldValue.attempt_id == attempt.id)).all()
    values = {
        fv.field_name: json.loads(fv.value) if fv.field_name == "line_items" else fv.value
        for fv in rows
    }
    extraction = InvoiceExtraction.model_validate(values)
    confidence = {fv.field_name: fv.confidence for fv in rows}
    signals = {
        field: Signals(*(Decimal(v) for v in triple))
        for field, triple in attempt.raw_output["signals"].items()
    }
    return extraction, confidence, signals


def _stored_value(ext: InvoiceExtraction, field: str) -> str | None:
    if field == "line_items":
        return json.dumps([item.model_dump(mode="json") for item in ext.line_items])
    return field_text(ext, field)


def extract_tier(
    session: Session,
    doc: Document,
    tier: str,
    store: ObjectStore,
    llm: LLMClient,
    fields: tuple[str, ...] | None = None,
    ocr: OCRResult | None = None,
    notes: dict[str, str] | None = None,
) -> ExtractionAttempt | None:
    """Run one tier on a document (optionally for some fields, or for flagged fields with
    escalation `notes`) and add its attempt to the session. Idempotent per (document, tier):
    if that attempt exists, nothing is called or written and None is returned. The caller
    commits.
    """
    exists = session.scalar(
        select(ExtractionAttempt.id).where(
            ExtractionAttempt.document_id == doc.id, ExtractionAttempt.tier == tier
        )
    )
    if exists is not None:
        return None
    with log_context(tier=tier):  # the model call lines carry the tier they ran on
        ocr = ocr or OCRResult.model_validate_json(store.get(ocr_key(doc.id)))
        run = run_extraction(tier, ocr, llm, fields=fields, notes=notes)
        log.info(
            "extracted",
            extra={"fields": {
                "prompt": run.prompt_version,
                "field_count": len(run.fields),
                "cost_usd": run.cost_usd,
                "latency_ms": run.latency_ms,
            }},
        )  # fmt: skip
        return _save_attempt(session, doc.id, tier, run, notes)


def _save_attempt(
    session: Session,
    document_id: uuid.UUID,
    tier: str,
    run: ExtractionRun,
    notes: dict[str, str] | None = None,
) -> ExtractionAttempt:
    attempt = ExtractionAttempt(
        document_id=document_id,
        tier=tier,
        model=run.llm.model,
        prompt_version=run.prompt_version,
        cost_usd=run.cost_usd,  # both samples when model_signal needed a second one
        latency_ms=run.latency_ms,
        raw_output={
            "response": run.llm.raw,
            "usage": asdict(run.llm.usage),
            "normalization_errors": run.normalization_errors,
            "gstin_repairs": run.gstin_repairs,
            "fields": list(run.fields),
            "notes": notes,  # escalation reasons sent to the model, if any
            # (validator, ocr, model) per field: why each confidence is what it is
            "signals": {
                field: [str(s.validator), str(s.ocr), str(s.model)]
                for field, s in run.signals.items()
            },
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
        session.add(
            FieldValue(
                attempt_id=attempt.id,
                field_name="line_items",
                value=_stored_value(run.extraction, "line_items"),
                confidence=run.confidence["line_items"],
                validator_passed=passed.get("line_items", True),
            )
        )
    return attempt
