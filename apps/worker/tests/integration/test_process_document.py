import json
import shutil
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from hisaab_api.models import Document, ExtractionAttempt, FieldValue
from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.ocr import OCRResult
from hisaab_worker.jobs import process
from hisaab_worker.llm import LLMError, SpendCapExceeded
from hisaab_worker.pipeline import ocr_key, page_key

SAMPLE = Path(__file__).resolve().parents[4] / "eval" / "datasets" / "synthetic-v1"


@pytest.fixture
def uploaded(session: Session, store) -> Document:
    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        storage_key=f"documents/{doc_id}/original.pdf",
        filename="0002.pdf",
        content_type="application/pdf",
    )
    store.put(doc.storage_key, (SAMPLE / "0002.pdf").read_bytes(), doc.content_type)
    session.add(doc)
    session.commit()
    return doc


def keys(store, doc_id: uuid.UUID) -> list[str]:
    resp = store._s3.list_objects_v2(Bucket=store.bucket, Prefix=f"documents/{doc_id}/")
    return sorted(o["Key"] for o in resp.get("Contents", []))


def count(session: Session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def status(session: Session, doc: Document) -> str:
    session.expire_all()
    return session.get(Document, doc.id).status


# --- OCR (W1D5) ---


def test_ocr_step_stores_pages_and_ocr_json(session, store, uploaded, llm, engine_factory) -> None:
    process(uploaded.id, session, store, engine_factory(), llm)

    result = OCRResult.model_validate_json(store.get(ocr_key(uploaded.id)))
    assert result.engine == "fake"
    assert result.pages[0].image_key == page_key(uploaded.id, 1)
    assert (result.pages[0].width, result.pages[0].height) == (2481, 3508)
    assert store.get(page_key(uploaded.id, 1)).startswith(b"\x89PNG")


def test_rerun_after_ocr_crash_completes_exactly_once(
    session, store, uploaded, llm, engine_factory
) -> None:
    with pytest.raises(RuntimeError):
        process(uploaded.id, session, store, engine_factory(crash=True), llm)
    session.rollback()
    assert status(session, uploaded) == "uploaded"
    assert ocr_key(uploaded.id) not in keys(store, uploaded.id)

    process(uploaded.id, session, store, engine_factory(), llm)

    assert status(session, uploaded) == "extracted"
    assert keys(store, uploaded.id) == sorted(
        [uploaded.storage_key, page_key(uploaded.id, 1), ocr_key(uploaded.id)]
    )
    assert count(session, ExtractionAttempt) == 1


def test_concurrent_duplicate_job_is_a_no_op(
    engine, session, store, uploaded, llm, engine_factory
) -> None:
    with Session(engine) as holder:  # another worker holding the row lock
        holder.execute(
            text("SELECT id FROM documents WHERE id = :id FOR UPDATE"), {"id": uploaded.id}
        )
        duplicate = engine_factory()
        process(uploaded.id, session, store, duplicate, llm)
        assert duplicate.calls == 0
        holder.rollback()
    assert status(session, uploaded) == "uploaded"


def test_missing_document_is_ignored(session, store, llm, engine_factory) -> None:
    process(uuid.uuid4(), session, store, engine_factory(), llm)


# --- cheap-tier extraction (W1D6) ---


def test_cheap_tier_writes_attempt_with_provenance_and_field_values(
    session, store, uploaded, llm, engine_factory
) -> None:
    process(uploaded.id, session, store, engine_factory(), llm)

    assert status(session, uploaded) == "extracted"
    attempt = session.scalars(select(ExtractionAttempt)).one()
    assert (attempt.tier, attempt.model, attempt.prompt_version) == (
        "cheap",
        "fake-cheap",
        "extract-v1",
    )
    # Two samples (config/confidence.yaml), each 1500 * $1 + 600 * $5 per million.
    assert attempt.cost_usd == Decimal("0.009000")
    assert attempt.latency_ms >= 0
    assert attempt.raw_output["response"] == {"id": "msg_fake"}
    assert attempt.raw_output["usage"]["input_tokens"] == 1500
    assert attempt.raw_output["second_sample"]["usage"]["input_tokens"] == 1500

    values = {
        fv.field_name: fv
        for fv in session.scalars(select(FieldValue).where(FieldValue.attempt_id == attempt.id))
    }
    assert set(values) == {*SCALAR_FIELDS, "line_items"}
    truth = json.loads((SAMPLE / "0002.json").read_text(encoding="utf-8"))
    for field in SCALAR_FIELDS:
        assert values[field].value == truth[field], field
    assert values["grand_total"].validator_passed is True
    assert all(fv.confidence is not None for fv in values.values())
    assert all(fv.validator_passed is not None for fv in values.values())
    # The fake OCR holds only the invoice number; both samples agree and validators pass.
    assert values["invoice_number"].confidence == Decimal("1.0000")
    assert values["seller_name"].confidence == Decimal("0.7000")  # not in the OCR text
    assert values["invoice_number"].bbox == {"page": 1, "x0": 1, "y0": 2, "x1": 3, "y1": 4}
    assert len(json.loads(values["line_items"].value)) == len(truth["line_items"])


def test_retried_job_makes_no_second_llm_call_and_no_duplicates(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    process(uploaded.id, session, store, engine_factory(), llm)
    calls = fake_provider.calls
    before = (
        keys(store, uploaded.id),
        count(session, ExtractionAttempt),
        count(session, FieldValue),
    )

    second_engine = engine_factory()
    process(uploaded.id, session, store, second_engine, llm)

    assert (second_engine.calls, fake_provider.calls) == (0, calls)
    after = (
        keys(store, uploaded.id),
        count(session, ExtractionAttempt),
        count(session, FieldValue),
    )
    assert after == before


def test_llm_failure_keeps_ocr_and_retry_resumes_at_extraction(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    fake_provider.fail = True
    with pytest.raises(LLMError):
        process(uploaded.id, session, store, engine_factory(), llm)
    session.rollback()
    assert status(session, uploaded) == "ocr_done"
    assert count(session, ExtractionAttempt) == 0

    fake_provider.fail = False
    retry_engine = engine_factory()
    process(uploaded.id, session, store, retry_engine, llm)
    assert retry_engine.calls == 0  # OCR not redone
    assert status(session, uploaded) == "extracted"
    assert count(session, ExtractionAttempt) == 1


def test_spend_cap_stops_extraction_without_writing_an_attempt(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    llm.daily_cap_usd = Decimal("0")
    with pytest.raises(SpendCapExceeded):
        process(uploaded.id, session, store, engine_factory(), llm)
    session.rollback()
    assert fake_provider.calls == 0
    assert status(session, uploaded) == "ocr_done"
    assert count(session, ExtractionAttempt) == 0


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract binary not installed")
def test_real_tesseract_ocr_text_contains_invoice_number(session, store, uploaded, llm) -> None:
    from hisaab_worker.ocr import TesseractEngine

    process(uploaded.id, session, store, TesseractEngine(), llm)
    result = OCRResult.model_validate_json(store.get(ocr_key(uploaded.id)))
    assert "INV/25-26/2009" in result.text


# --- strong tier and field subsets (W2D8) ---


def test_strong_tier_for_a_subset_writes_its_own_attempt(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    from hisaab_worker.jobs import extract_tier

    process(uploaded.id, session, store, engine_factory(), llm)  # cheap tier first
    doc = session.get(Document, uploaded.id)
    attempt = extract_tier(session, doc, "strong", store, llm, fields=("seller_gstin", "cgst"))
    session.commit()

    assert attempt is not None
    assert (attempt.tier, attempt.model, attempt.prompt_version) == (
        "strong",
        "fake-strong",
        "extract-v1+fields",
    )
    assert attempt.cost_usd == Decimal("0.090000")  # 1500 * $20 + 600 * $100 per million
    assert attempt.raw_output["fields"] == ["seller_gstin", "cgst"]
    names = set(
        session.scalars(select(FieldValue.field_name).where(FieldValue.attempt_id == attempt.id))
    )
    assert names == {"seller_gstin", "cgst"}
    assert set(fake_provider.last_schema.model_fields) == {"seller_gstin", "cgst"}

    # Idempotent per (document, tier): no second call, no second attempt.
    calls = fake_provider.calls
    assert extract_tier(session, doc, "strong", store, llm, fields=("cgst",)) is None
    assert fake_provider.calls == calls
    tiers = session.scalars(
        select(ExtractionAttempt.tier).where(ExtractionAttempt.document_id == uploaded.id)
    ).all()
    assert sorted(tiers) == ["cheap", "strong"]
