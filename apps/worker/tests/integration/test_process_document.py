import shutil
import uuid
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from hisaab_api.models import Document, ExtractionAttempt
from hisaab_schemas.ocr import OCRResult, OCRWord
from hisaab_worker.jobs import process
from hisaab_worker.pipeline import ocr_key, page_key

SAMPLE_PDF = Path(__file__).resolve().parents[4] / "eval" / "datasets" / "synthetic-v1" / "0002.pdf"


class FakeEngine:
    """Stands in for Tesseract so job logic is tested anywhere; can crash on demand."""

    name = "fake"

    def __init__(self, crash: bool = False) -> None:
        self.crash = crash
        self.calls = 0

    def read(self, image):
        self.calls += 1
        if self.crash:
            raise RuntimeError("simulated worker kill mid-job")
        return "INV/25-26/2009", [OCRWord(text="INV/25-26/2009", conf=95.0, bbox=(1, 2, 3, 4))]


@pytest.fixture
def uploaded(session: Session, store) -> Document:
    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        storage_key=f"documents/{doc_id}/original.pdf",
        filename="0002.pdf",
        content_type="application/pdf",
    )
    store.put(doc.storage_key, SAMPLE_PDF.read_bytes(), doc.content_type)
    session.add(doc)
    session.commit()
    return doc


def keys(store, doc_id: uuid.UUID) -> list[str]:
    resp = store._s3.list_objects_v2(Bucket=store.bucket, Prefix=f"documents/{doc_id}/")
    return sorted(o["Key"] for o in resp.get("Contents", []))


def row_counts(session: Session) -> tuple[int, int]:
    return (
        session.scalar(select(func.count()).select_from(Document)),
        session.scalar(select(func.count()).select_from(ExtractionAttempt)),
    )


def test_uploaded_document_reaches_ocr_done(session, store, uploaded) -> None:
    process(uploaded.id, session, store, FakeEngine())

    session.refresh(uploaded)
    assert uploaded.status == "ocr_done"
    result = OCRResult.model_validate_json(store.get(ocr_key(uploaded.id)))
    assert result.engine == "fake"
    assert result.pages[0].image_key == page_key(uploaded.id, 1)
    assert (result.pages[0].width, result.pages[0].height) == (2481, 3508)
    assert store.get(page_key(uploaded.id, 1)).startswith(b"\x89PNG")


def test_retried_job_skips_finished_work_and_writes_no_duplicates(session, store, uploaded) -> None:
    process(uploaded.id, session, store, FakeEngine())
    before = (keys(store, uploaded.id), row_counts(session))

    second = FakeEngine()
    process(uploaded.id, session, store, second)

    assert second.calls == 0  # OCR not redone
    assert (keys(store, uploaded.id), row_counts(session)) == before


def test_rerun_after_mid_job_crash_completes_exactly_once(session, store, uploaded) -> None:
    with pytest.raises(RuntimeError):
        process(uploaded.id, session, store, FakeEngine(crash=True))
    session.rollback()
    session.refresh(uploaded)
    assert uploaded.status == "uploaded"  # crash left the document unfinished
    assert ocr_key(uploaded.id) not in keys(store, uploaded.id)

    process(uploaded.id, session, store, FakeEngine())

    session.refresh(uploaded)
    assert uploaded.status == "ocr_done"
    assert keys(store, uploaded.id) == sorted(
        [uploaded.storage_key, page_key(uploaded.id, 1), ocr_key(uploaded.id)]
    )


def test_concurrent_duplicate_job_is_a_no_op(engine, session, store, uploaded) -> None:
    with Session(engine) as holder:  # another worker holding the row lock
        holder.execute(
            text("SELECT id FROM documents WHERE id = :id FOR UPDATE"), {"id": uploaded.id}
        )
        duplicate = FakeEngine()
        process(uploaded.id, session, store, duplicate)
        assert duplicate.calls == 0
        holder.rollback()

    session.refresh(uploaded)
    assert uploaded.status == "uploaded"


def test_missing_document_is_ignored(session, store) -> None:
    process(uuid.uuid4(), session, store, FakeEngine())


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract binary not installed")
def test_real_tesseract_ocr_text_contains_invoice_number(session, store, uploaded) -> None:
    from hisaab_worker.ocr import TesseractEngine

    process(uploaded.id, session, store, TesseractEngine())
    result = OCRResult.model_validate_json(store.get(ocr_key(uploaded.id)))
    assert "INV/25-26/2009" in result.text
