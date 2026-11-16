"""RQ job entry points. Jobs are keyed on (document_id, tier) and safe to retry or kill."""

import logging
import uuid
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.db import get_engine
from hisaab_api.models import Document
from hisaab_api.storage import ObjectStore, get_store
from hisaab_worker.ocr import OCREngine, TesseractEngine
from hisaab_worker.pipeline import run_ocr

log = logging.getLogger(__name__)


@lru_cache
def get_ocr_engine() -> OCREngine:
    return TesseractEngine()


def process_document(document_id: str) -> None:
    """The cheap-tier job enqueued by POST /documents."""
    with Session(get_engine()) as session:
        process(uuid.UUID(document_id), session, get_store(), get_ocr_engine())


def process(
    document_id: uuid.UUID, session: Session, store: ObjectStore, engine: OCREngine
) -> None:
    # Lock the row for the whole job; skip_locked makes a concurrent duplicate job a no-op.
    doc = session.scalars(
        select(Document).where(Document.id == document_id).with_for_update(skip_locked=True)
    ).first()
    if doc is None:
        log.info("document %s missing or already being processed; skipping", document_id)
        session.rollback()
        return

    if doc.status == "uploaded":
        run_ocr(doc.id, doc.storage_key, doc.content_type, store, engine)
        doc.status = "ocr_done"
    # W1D6: cheap-tier extraction runs here when status is ocr_done.
    session.commit()
