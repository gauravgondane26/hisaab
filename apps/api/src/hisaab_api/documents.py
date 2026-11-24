import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile, status
from rq import Queue
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from hisaab_api.db import get_session
from hisaab_api.models import PIPELINE_STEPS, Document, ExtractionAttempt, FieldValue, FinalField
from hisaab_api.queue import enqueue_document, get_queue
from hisaab_api.settings import get_settings
from hisaab_api.storage import ObjectStore, get_store
from hisaab_schemas.api import (
    BBox,
    DocumentCreated,
    DocumentDetail,
    DocumentListItem,
    DocumentSummary,
    FinalFieldOut,
    PageOut,
)

router = APIRouter(prefix="/documents", tags=["documents"])

# Storage-key prefix of eval dataset documents (eval/runner/seed.py writes datasets/<name>/...).
DATASET_PREFIX = "datasets/"

# Magic bytes -> (content type, extension). The client's declared type is not trusted.
SIGNATURES = [
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
]


def detect_type(data: bytes) -> tuple[str, str] | None:
    for magic, content_type, ext in SIGNATURES:
        if data.startswith(magic):
            return content_type, ext
    return None


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DocumentCreated)
def upload_document(
    file: UploadFile,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[ObjectStore, Depends(get_store)],
    queue: Annotated[Queue, Depends(get_queue)],
) -> DocumentCreated:
    limit = get_settings().max_upload_bytes
    data = file.file.read(limit + 1)
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "empty file")
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"file exceeds {limit} bytes")
    detected = detect_type(data)
    if detected is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "only PDF, PNG or JPEG")
    content_type, ext = detected

    doc_id = uuid.uuid4()
    key = f"documents/{doc_id}/original.{ext}"
    # Store the object first: a failed insert leaves a harmless orphan object,
    # whereas the reverse would leave a row pointing at nothing.
    store.put(key, data, content_type)
    doc = Document(
        id=doc_id,
        storage_key=key,
        filename=file.filename or f"upload.{ext}",
        content_type=content_type,
    )
    session.add(doc)
    session.commit()
    enqueue_document(queue, doc.id)
    return DocumentCreated(id=doc.id, status=doc.status)


def _summary(doc: Document) -> DocumentSummary:
    return DocumentSummary.model_validate(doc, from_attributes=True)


# Queue order: work for a reviewer, then jobs still running, then failures, then done.
STATUS_RANK = case(
    {"needs_review": 0, "uploaded": 1, "ocr_done": 1, "extracted": 1, "failed": 2},
    value=Document.status,
    else_=3,
)


def _field_counts():
    """Per document: final fields, how many need review, and the lowest confidence, read
    from the field_values row of the attempt whose tier produced each final value."""
    return (
        select(
            FinalField.document_id,
            func.count().label("field_count"),
            func.count().filter(FinalField.needs_review).label("review_count"),
            func.min(FieldValue.confidence).label("min_confidence"),
        )
        .outerjoin(
            ExtractionAttempt,
            and_(
                ExtractionAttempt.document_id == FinalField.document_id,
                ExtractionAttempt.tier == FinalField.accepted_from_tier,
            ),
        )
        .outerjoin(
            FieldValue,
            and_(
                FieldValue.attempt_id == ExtractionAttempt.id,
                FieldValue.field_name == FinalField.field_name,
            ),
        )
        .group_by(FinalField.document_id)
        .subquery()
    )


@router.get("", response_model=list[DocumentListItem])
def list_documents(
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DocumentListItem]:
    """Uploads in review order: needs review, then processing, failed, done; within each,
    lowest confidence first, then newest. Sorted here so `limit` never hides review work."""
    counts = _field_counts()
    rows = session.execute(
        select(
            Document,
            func.coalesce(counts.c.field_count, 0),
            func.coalesce(counts.c.review_count, 0),
            counts.c.min_confidence,
        )
        .outerjoin(counts, counts.c.document_id == Document.id)
        # Eval datasets are seeded as documents under DATASET_PREFIX and never get final
        # fields, so they don't belong in a reviewer's queue.
        .where(Document.storage_key.not_like(f"{DATASET_PREFIX}%"))
        .order_by(
            STATUS_RANK,
            counts.c.min_confidence.asc().nulls_last(),
            Document.created_at.desc(),
        )
        .limit(limit)
    )
    return [
        DocumentListItem(
            **_summary(doc).model_dump(),
            field_count=field_count,
            review_count=review_count,
            min_confidence=min_confidence,
        )
        for doc, field_count, review_count, min_confidence in rows
    ]


# Object keys the worker writes (hisaab_worker.pipeline.ocr_key / page_key).
def _ocr_key(document_id: uuid.UUID) -> str:
    return f"documents/{document_id}/ocr.json"


def _page_key(document_id: uuid.UUID, number: int) -> str:
    return f"documents/{document_id}/pages/{number}.png"


def _pages(store: ObjectStore, document_id: uuid.UUID) -> list[PageOut]:
    """Page sizes from the stored OCR result; none before OCR has run."""
    try:
        ocr = json.loads(store.get(_ocr_key(document_id)))
    except store.missing:
        return []
    return [
        PageOut(
            number=p["number"],
            width=p["width"],
            height=p["height"],
            image_url=f"/documents/{document_id}/pages/{p['number']}",
        )
        for p in ocr["pages"]
    ]


# Where to point a field's box: the tier that produced the value, or for a human value, where
# the model read the field (the strong tier saw it last).
BOX_TIERS = {"cheap": ("cheap",), "strong": ("strong",), "human": ("strong", "cheap")}


def _readings(session: Session, document_id: uuid.UUID) -> dict[tuple[str, str], FieldValue]:
    """Every model reading of the document, keyed by (field, tier)."""
    rows = session.execute(
        select(FieldValue, ExtractionAttempt.tier)
        .join(ExtractionAttempt, ExtractionAttempt.id == FieldValue.attempt_id)
        .where(ExtractionAttempt.document_id == document_id)
    )
    return {(value.field_name, tier): value for value, tier in rows}


def document_detail(session: Session, store: ObjectStore, doc: Document) -> DocumentDetail:
    fields = session.scalars(
        select(FinalField).where(FinalField.document_id == doc.id).order_by(FinalField.field_name)
    )
    readings = _readings(session, doc.id)
    final_fields = []
    for f in fields:
        # Confidence belongs to the reading that produced the value; a human value has none.
        produced = readings.get((f.field_name, f.accepted_from_tier))
        # A missing box is stored as JSON null, not SQL NULL, so test the value itself.
        boxes = (readings.get((f.field_name, t)) for t in BOX_TIERS[f.accepted_from_tier])
        bbox = next((r.bbox for r in boxes if r is not None and r.bbox), None)
        final_fields.append(
            FinalFieldOut.model_validate(f, from_attributes=True).model_copy(
                update={
                    "confidence": produced.confidence if produced else None,
                    "bbox": BBox.model_validate(bbox) if bbox else None,
                }
            )
        )
    return DocumentDetail(
        **_summary(doc).model_dump(), pages=_pages(store, doc.id), final_fields=final_fields
    )


def _document_or_404(session: Session, document_id: uuid.UUID) -> Document:
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return doc


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(
    document_id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[ObjectStore, Depends(get_store)],
) -> DocumentDetail:
    return document_detail(session, store, _document_or_404(session, document_id))


# The status each worker step starts from: a retry puts a failed document back there.
STEP_STATUS = {step: status_ for status_, step in PIPELINE_STEPS.items()}


@router.post(
    "/{document_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DocumentDetail,
    responses={404: {"description": "No such document"}, 409: {"description": "Nothing to run"}},
)
def retry_document(
    document_id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[ObjectStore, Depends(get_store)],
    queue: Annotated[Queue, Depends(get_queue)],
) -> DocumentDetail:
    """Run a document's unfinished steps again. A failed document goes back to the status
    its failed step starts from, so the steps before it are not redone; one left mid-pipeline
    with no job pending (its worker killed once too often) is queued again. Retrying while a
    job is pending queues nothing new."""
    # skip_locked: a worker holding the row is running a step right now.
    doc = session.scalars(
        select(Document).where(Document.id == document_id).with_for_update(skip_locked=True)
    ).first()
    if doc is None:
        _document_or_404(session, document_id)
        raise HTTPException(status.HTTP_409_CONFLICT, "the document is being processed")
    if doc.status == "failed":
        # A failure without a step (none are written that way) starts over; every step is
        # safe to rerun.
        doc.status = STEP_STATUS.get(doc.failed_step, "uploaded")
        doc.failed_step = doc.failure_reason = None
    elif doc.status not in PIPELINE_STEPS:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"nothing to retry: the document is {doc.status}"
        )
    session.commit()  # before enqueueing, so the job sees the status it resumes from
    enqueue_document(queue, doc.id)
    return document_detail(session, store, doc)


@router.get(
    "/{document_id}/pages/{number}",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, 404: {"description": "No such page"}},
)
def get_page_image(
    document_id: uuid.UUID,
    number: int,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[ObjectStore, Depends(get_store)],
) -> Response:
    """A rendered page as PNG, streamed from object storage (the browser can't reach it)."""
    _document_or_404(session, document_id)
    try:
        png = store.get(_page_key(document_id, number))
    except store.missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "page not found") from None
    # Pages are re-rendered deterministically, so a short private cache is safe.
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
