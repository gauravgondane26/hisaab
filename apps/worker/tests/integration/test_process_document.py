import json
import shutil
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from hisaab_api.models import Document, ExtractionAttempt, FieldValue, FinalField
from hisaab_api.settings import get_settings
from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.ocr import OCRResult, OCRWord
from hisaab_worker.jobs import BACKOFF_S, process, run_job
from hisaab_worker.llm import LLMError, SpendCapExceeded, TransientLLMError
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

    assert status(session, uploaded) == "needs_review"  # ran through to the cascade
    assert keys(store, uploaded.id) == sorted(
        [uploaded.storage_key, page_key(uploaded.id, 1), ocr_key(uploaded.id)]
    )
    assert count(session, ExtractionAttempt) == 2  # cheap + strong, each once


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
    session, store, uploaded, llm, engine_factory, tmp_path
) -> None:
    # Two cheap samples (still supported by config, though the default is one since decision
    # 012), so the second sample's provenance and the agreement signal are covered too.
    real = Path("config/confidence.yaml").read_text(encoding="utf-8")
    two = tmp_path / "confidence.yaml"
    two.write_text(real.replace("cheap: 1", "cheap: 2"), encoding="utf-8")
    settings = get_settings()
    original, settings.confidence_path = settings.confidence_path, str(two)
    try:
        process(uploaded.id, session, store, engine_factory(), llm)
    finally:
        settings.confidence_path = original

    # The fake OCR holds only the invoice number, so most fields escalate and, still not found
    # in the OCR after the strong tier, end up needing review.
    assert status(session, uploaded) == "needs_review"
    attempt = session.scalars(
        select(ExtractionAttempt).where(ExtractionAttempt.tier == "cheap")
    ).one()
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
    # The fake OCR holds only the invoice number (word confidence 95); both samples agree and
    # validators pass: 0.5 + 0.3 * 0.95 + 0.2.
    assert values["invoice_number"].confidence == Decimal("0.9850")
    assert values["seller_name"].confidence == Decimal("0.7000")  # not in the OCR text
    assert values["invoice_number"].bbox == {
        "page": 1,
        "x0": 1,
        "y0": 2,
        "x1": 3,
        "y1": 4,
        "conf": 95.0,
    }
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
    assert status(session, uploaded) == "needs_review"
    tiers = session.scalars(select(ExtractionAttempt.tier).order_by(ExtractionAttempt.tier)).all()
    assert tiers == ["cheap", "strong"]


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
    session, store, uploaded, llm, fake_provider, engine_factory, monkeypatch
) -> None:
    from hisaab_worker.jobs import extract_tier

    # Threshold 0: the cascade escalates nothing, leaving the strong slot for this test.
    monkeypatch.setattr(get_settings(), "escalation_threshold", Decimal("0"))
    process(uploaded.id, session, store, engine_factory(), llm)  # cheap tier first
    assert status(session, uploaded) == "done"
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


# --- cascade router (W2D10) ---


TRUTH = json.loads((SAMPLE / "0002.json").read_text(encoding="utf-8"))
BAD_GSTIN = "07EDRPE0846V7ZX"  # wrong check character; repair can't fix it


class PrintedEngine:
    """Fake OCR that reads every true value of invoice 0002, so the cheap tier is confident."""

    name = "fake-printed"

    def read(self, image):
        texts = [str(v) for k, v in TRUTH.items() if k != "line_items"]
        texts += [i["taxable_value"] for i in TRUTH["line_items"]]
        words = [
            OCRWord(text=t, conf=95.0, bbox=(0, 30 * n, 100, 30 * n + 20))
            for n, t in enumerate(texts)
        ]
        return "\n".join(texts), words


def finals(session: Session, doc: Document) -> dict[str, FinalField]:
    rows = session.scalars(select(FinalField).where(FinalField.document_id == doc.id))
    return {f.field_name: f for f in rows}


def test_document_finishes_with_fields_from_two_tiers(
    session, store, uploaded, llm, fake_provider
) -> None:
    from conftest import truth_as_printed
    from hisaab_worker.pipeline import ALL_FIELDS

    fake_provider.outputs["fake-cheap"] = truth_as_printed().model_copy(
        update={"seller_gstin": BAD_GSTIN}
    )
    process(uploaded.id, session, store, PrintedEngine(), llm)

    assert status(session, uploaded) == "done"
    strong = session.scalars(
        select(ExtractionAttempt).where(ExtractionAttempt.tier == "strong")
    ).one()
    assert strong.prompt_version == "extract-v1-escalate"
    assert strong.raw_output["fields"] == ["seller_gstin"]  # only the flagged field
    assert "gstin check failed" in strong.raw_output["notes"]["seller_gstin"]
    assert BAD_GSTIN in fake_provider.last_user  # the model is told what was read and why
    assert "Copy them exactly, even if they look wrong" not in fake_provider.last_system

    final = finals(session, uploaded)
    assert set(final) == set(ALL_FIELDS)
    assert final["seller_gstin"].value == TRUTH["seller_gstin"]
    assert final["seller_gstin"].accepted_from_tier == "strong"
    assert {f.accepted_from_tier for n, f in final.items() if n != "seller_gstin"} == {"cheap"}
    assert not any(f.needs_review for f in final.values())


def test_strong_step_killed_mid_call_retries_cleanly(
    session, store, uploaded, llm, fake_provider
) -> None:
    from conftest import truth_as_printed

    fake_provider.outputs["fake-cheap"] = truth_as_printed().model_copy(
        update={"seller_gstin": BAD_GSTIN}
    )
    fake_provider.fail_model = "fake-strong"  # the worker dies during the strong call
    with pytest.raises(LLMError):
        process(uploaded.id, session, store, PrintedEngine(), llm)
    session.rollback()
    assert status(session, uploaded) == "extracted"  # cheap tier kept, nothing half-written
    assert count(session, ExtractionAttempt) == 1
    assert count(session, FinalField) == 0
    cheap_calls = fake_provider.calls_by_model["fake-cheap"]

    fake_provider.fail_model = None
    process(uploaded.id, session, store, PrintedEngine(), llm)
    assert status(session, uploaded) == "done"
    assert fake_provider.calls_by_model["fake-cheap"] == cheap_calls  # cheap tier not redone
    assert count(session, ExtractionAttempt) == 2
    assert count(session, FinalField) == len(SCALAR_FIELDS) + 1

    # A third run of a finished document calls nothing and writes nothing.
    calls, rows = fake_provider.calls, count(session, FinalField)
    process(uploaded.id, session, store, PrintedEngine(), llm)
    assert (fake_provider.calls, count(session, FinalField)) == (calls, rows)


# --- failure states (W7D43) ---


def failure(session: Session, doc: Document) -> tuple[str, str | None, str | None]:
    session.expire_all()
    row = session.get(Document, doc.id)
    return row.status, row.failed_step, row.failure_reason


def test_unreadable_pdf_fails_at_ocr_with_the_reason(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    store.put(uploaded.storage_key, b"%PDF-1.7\nnot really a pdf", uploaded.content_type)
    ocr = engine_factory()
    run_job(uploaded.id, session, store, ocr, llm)

    assert failure(session, uploaded) == (
        "failed",
        "ocr",
        "PdfiumError: Failed to load document (PDFium: Data format error).",
    )
    assert (ocr.calls, fake_provider.calls) == (0, 0)


def test_ocr_error_fails_at_ocr(session, store, uploaded, llm, engine_factory) -> None:
    run_job(uploaded.id, session, store, engine_factory(crash=True), llm)

    assert failure(session, uploaded) == (
        "failed",
        "ocr",
        "RuntimeError: simulated worker kill mid-job",
    )
    assert ocr_key(uploaded.id) not in keys(store, uploaded.id)


def test_model_error_fails_at_extract_and_keeps_the_ocr(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    fake_provider.fail = True
    run_job(uploaded.id, session, store, engine_factory(), llm)

    assert failure(session, uploaded) == (
        "failed",
        "extract",
        "LLMError: simulated provider outage",
    )
    assert ocr_key(uploaded.id) in keys(store, uploaded.id)  # a retry starts at extraction
    assert count(session, ExtractionAttempt) == 0


def test_spend_cap_fails_at_extract_and_says_so(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    llm.daily_cap_usd = Decimal("0")
    run_job(uploaded.id, session, store, engine_factory(), llm)

    status_, step, reason = failure(session, uploaded)
    assert (status_, step) == ("failed", "extract")
    assert reason.startswith("SpendCapExceeded: ") and "MAX_DAILY_SPEND_USD" in reason
    assert fake_provider.calls == 0


def test_strong_tier_error_fails_at_cascade_and_keeps_the_cheap_attempt(
    session, store, uploaded, llm, fake_provider
) -> None:
    from conftest import truth_as_printed

    fake_provider.outputs["fake-cheap"] = truth_as_printed().model_copy(
        update={"seller_gstin": BAD_GSTIN}
    )
    fake_provider.fail_model = "fake-strong"
    run_job(uploaded.id, session, store, PrintedEngine(), llm)

    assert failure(session, uploaded) == (
        "failed",
        "cascade",
        "LLMError: simulated provider outage",
    )
    assert session.scalars(select(ExtractionAttempt.tier)).all() == ["cheap"]
    assert count(session, FinalField) == 0


def test_a_failed_document_is_left_alone(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    fake_provider.fail = True
    run_job(uploaded.id, session, store, engine_factory(), llm)
    fake_provider.fail = False
    calls = fake_provider.calls

    stray = engine_factory()
    run_job(uploaded.id, session, store, stray, llm)  # e.g. a duplicate job

    assert (stray.calls, fake_provider.calls) == (0, calls)
    assert failure(session, uploaded)[:2] == ("failed", "extract")


# --- transient errors: retried with backoff (W7D43) ---

OUTAGE = TransientLLMError("fake-cheap: Connection error.")


def test_transient_error_asks_for_a_retry_and_fails_nothing(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    fake_provider.fail, fake_provider.error = True, OUTAGE
    retry = run_job(uploaded.id, session, store, engine_factory(), llm)

    assert (retry.max, retry.intervals) == (len(BACKOFF_S), list(BACKOFF_S))
    assert failure(session, uploaded) == ("ocr_done", None, None)  # OCR kept, nothing failed


def test_transient_error_on_the_last_try_fails_the_document(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    fake_provider.fail, fake_provider.error = True, OUTAGE
    retry = run_job(uploaded.id, session, store, engine_factory(), llm, retries=len(BACKOFF_S))

    assert retry is None
    assert failure(session, uploaded) == (
        "failed",
        "extract",
        f"after {len(BACKOFF_S) + 1} tries: TransientLLMError: fake-cheap: Connection error.",
    )


def test_rq_runs_the_retry_after_the_backoff(
    engine, session, store, queue, uploaded, llm, fake_provider, engine_factory, monkeypatch
) -> None:
    """Through a real (in-process) RQ worker: the job's Retry puts it in the scheduled
    registry, due after the first backoff, and RQ's retry count reaches the job."""
    from rq import SimpleWorker
    from rq.job import JobStatus
    from rq.utils import now

    import hisaab_worker.jobs as jobs
    from hisaab_api.queue import enqueue_document

    monkeypatch.setattr(jobs, "get_engine", lambda: engine)
    monkeypatch.setattr(jobs, "get_store", lambda: store)
    monkeypatch.setattr(jobs, "get_ocr_engine", engine_factory)
    monkeypatch.setattr(jobs, "get_llm_client", lambda: llm)
    fake_provider.fail, fake_provider.error = True, OUTAGE

    job = enqueue_document(queue, uploaded.id)
    started = now()
    SimpleWorker([queue], connection=queue.connection).work(burst=True)

    job.refresh()
    assert job.get_status() == JobStatus.SCHEDULED
    assert job.number_of_retries == 1
    wait = (queue.scheduled_job_registry.get_scheduled_time(job) - started).total_seconds()
    assert BACKOFF_S[0] - 5 < wait <= BACKOFF_S[0] + 1
    assert status(session, uploaded) == "ocr_done"

    # The final try, as the scheduler would enqueue it after the last backoff.
    job.number_of_retries = len(BACKOFF_S)
    job.save()
    queue.scheduled_job_registry.remove(job)
    queue.enqueue_job(job)
    SimpleWorker([queue], connection=queue.connection).work(burst=True)

    assert failure(session, uploaded)[:2] == ("failed", "extract")
    assert job.get_status(refresh=True) == JobStatus.FINISHED  # the document holds the failure


# --- retry through the API (W7D44): only the unfinished steps run again ---


def test_retry_after_an_extraction_failure_does_not_redo_ocr(
    engine, session, store, uploaded, llm, fake_provider, engine_factory, client, queue
) -> None:
    fake_provider.fail = True
    run_job(uploaded.id, session, store, engine_factory(), llm)
    assert failure(session, uploaded)[:2] == ("failed", "extract")

    assert client.post(f"/documents/{uploaded.id}/retry").status_code == 202
    assert queue.count == 1
    fake_provider.fail = False
    ocr = engine_factory()
    with Session(engine) as job_session:  # the queued job, in its own session
        run_job(uploaded.id, job_session, store, ocr, llm)

    assert ocr.calls == 0
    assert failure(session, uploaded) == ("needs_review", None, None)
    tiers = session.scalars(select(ExtractionAttempt.tier).order_by(ExtractionAttempt.tier)).all()
    assert tiers == ["cheap", "strong"]  # each once


def test_retry_after_a_strong_tier_failure_keeps_the_cheap_attempt(
    engine, session, store, uploaded, llm, fake_provider, client
) -> None:
    from conftest import truth_as_printed

    fake_provider.outputs["fake-cheap"] = truth_as_printed().model_copy(
        update={"seller_gstin": BAD_GSTIN}
    )
    fake_provider.fail_model = "fake-strong"
    run_job(uploaded.id, session, store, PrintedEngine(), llm)
    assert failure(session, uploaded)[:2] == ("failed", "cascade")
    cheap_calls = fake_provider.calls_by_model["fake-cheap"]

    assert client.post(f"/documents/{uploaded.id}/retry").json()["status"] == "extracted"
    fake_provider.fail_model = None
    with Session(engine) as job_session:  # the queued job, in its own session
        run_job(uploaded.id, job_session, store, PrintedEngine(), llm)

    assert status(session, uploaded) == "done"
    assert fake_provider.calls_by_model["fake-cheap"] == cheap_calls  # cheap tier not redone
    assert count(session, ExtractionAttempt) == 2
    assert count(session, FinalField) == len(SCALAR_FIELDS) + 1


# --- input edge cases (W7D47) ---


class PagedEngine:
    """Fake OCR that reads a different line on each page, in order."""

    name = "fake-paged"

    def __init__(self, *texts: str) -> None:
        self.texts = list(texts)
        self.calls = 0

    def read(self, image):
        text = self.texts[self.calls]
        self.calls += 1
        words = [OCRWord(text=t, conf=95.0, bbox=(10, 10, 200, 40)) for t in text.split()]
        return text, words


def stored_as(store, doc: Document, data: bytes, content_type: str) -> Document:
    store.put(doc.storage_key, data, content_type)
    doc.content_type = content_type
    return doc


def pdf_pages(source: bytes, copies: int) -> bytes:
    """`copies` copies of the first page of `source`, as one PDF."""
    import io

    import pypdfium2

    src, out = pypdfium2.PdfDocument(source), pypdfium2.PdfDocument.new()
    out.import_pages(src, [0] * copies)
    buf = io.BytesIO()
    out.save(buf)
    out.close(), src.close()
    return buf.getvalue()


def test_multi_page_invoice_is_read_page_by_page_and_boxed_on_the_right_page(
    session, store, uploaded, llm, fake_provider
) -> None:
    stored_as(store, uploaded, pdf_pages((SAMPLE / "0002.pdf").read_bytes(), 2), "application/pdf")
    engine = PagedEngine(TRUTH["invoice_number"], f"Grand total {TRUTH['grand_total']}")
    run_job(uploaded.id, session, store, engine, llm)

    ocr = OCRResult.model_validate_json(store.get(ocr_key(uploaded.id)))
    assert [p.number for p in ocr.pages] == [1, 2]
    assert {page_key(uploaded.id, 1), page_key(uploaded.id, 2)} <= set(keys(store, uploaded.id))
    assert "--- page 2 ---\nGrand total" in fake_provider.last_user  # the model sees both pages
    cheap = session.scalars(
        select(ExtractionAttempt).where(ExtractionAttempt.tier == "cheap")
    ).one()
    boxes = {
        fv.field_name: fv.bbox
        for fv in session.scalars(select(FieldValue).where(FieldValue.attempt_id == cheap.id))
    }
    assert boxes["invoice_number"]["page"] == 1
    assert boxes["grand_total"]["page"] == 2


def test_blank_document_fails_at_ocr_before_any_model_call(
    session, store, uploaded, llm, fake_provider
) -> None:
    run_job(uploaded.id, session, store, PagedEngine(""), llm)

    assert failure(session, uploaded) == (
        "failed",
        "ocr",
        "UnusableDocument: no text found on any page (blank, or too faint to read)",
    )
    assert fake_provider.calls == 0
    # The pages and ocr.json are kept, so the viewer shows what was uploaded.
    assert {page_key(uploaded.id, 1), ocr_key(uploaded.id)} <= set(keys(store, uploaded.id))


def test_pdf_over_the_page_limit_fails_at_ocr_without_rendering(
    session, store, uploaded, llm, fake_provider, engine_factory
) -> None:
    from hisaab_worker.pages import MAX_PAGES

    stored_as(
        store, uploaded, pdf_pages((SAMPLE / "0002.pdf").read_bytes(), MAX_PAGES + 1),
        "application/pdf",
    )  # fmt: skip
    ocr = engine_factory()
    run_job(uploaded.id, session, store, ocr, llm)

    assert failure(session, uploaded) == (
        "failed",
        "ocr",
        f"UnusableDocument: the PDF has {MAX_PAGES + 1} pages; the limit is {MAX_PAGES}",
    )
    assert (ocr.calls, fake_provider.calls) == (0, 0)
    assert page_key(uploaded.id, 1) not in keys(store, uploaded.id)


def test_image_upload_runs_through_the_job_like_a_pdf(
    session, store, uploaded, llm, engine_factory
) -> None:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (800, 1100), (0, 0, 0, 0)).save(buf, format="PNG")  # transparent scan
    stored_as(store, uploaded, buf.getvalue(), "image/png")
    session.commit()
    run_job(uploaded.id, session, store, engine_factory(), llm)

    ocr = OCRResult.model_validate_json(store.get(ocr_key(uploaded.id)))
    assert [(p.number, p.width, p.height) for p in ocr.pages] == [(1, 800, 1100)]
    page = Image.open(io.BytesIO(store.get(page_key(uploaded.id, 1))))
    assert page.getpixel((400, 550)) == (255, 255, 255)  # flattened onto white
    assert status(session, uploaded) == "needs_review"
