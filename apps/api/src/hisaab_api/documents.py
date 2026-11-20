import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, status
from rq import Queue
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from hisaab_api.db import get_session
from hisaab_api.models import Document, ExtractionAttempt, FieldValue, FinalField
from hisaab_api.queue import enqueue_document, get_queue
from hisaab_api.settings import get_settings
from hisaab_api.storage import ObjectStore, get_store
from hisaab_schemas.api import (
    DocumentCreated,
    DocumentDetail,
    DocumentListItem,
    DocumentSummary,
    FinalFieldOut,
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


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(
    document_id: uuid.UUID, session: Annotated[Session, Depends(get_session)]
) -> DocumentDetail:
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    fields = session.scalars(
        select(FinalField).where(FinalField.document_id == doc.id).order_by(FinalField.field_name)
    )
    return DocumentDetail(
        **_summary(doc).model_dump(),
        final_fields=[FinalFieldOut.model_validate(f, from_attributes=True) for f in fields],
    )
