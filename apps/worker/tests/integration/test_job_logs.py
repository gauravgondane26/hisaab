"""Worker logs (W7D48): every line a job writes carries its document, tier and the request
that queued it, run through a real (in-process) RQ worker."""

import uuid
from pathlib import Path

import pytest
from rq import SimpleWorker

import hisaab_worker.jobs as jobs
from hisaab_api.models import Document
from hisaab_worker.__main__ import JobContext

SAMPLE = Path(__file__).resolve().parents[4] / "eval" / "datasets" / "synthetic-v1" / "0002.pdf"


@pytest.fixture
def uploaded_doc(session, store) -> Document:
    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        storage_key=f"documents/{doc_id}/original.pdf",
        filename="0002.pdf",
        content_type="application/pdf",
    )
    store.put(doc.storage_key, SAMPLE.read_bytes(), doc.content_type)
    session.add(doc)
    session.commit()
    return doc


def test_job_lines_carry_document_tier_step_and_the_uploads_request_id(
    engine, session, store, client, queue, llm, engine_factory, monkeypatch, log_lines
) -> None:
    monkeypatch.setattr(jobs, "get_engine", lambda: engine)
    monkeypatch.setattr(jobs, "get_store", lambda: store)
    monkeypatch.setattr(jobs, "get_ocr_engine", engine_factory)
    monkeypatch.setattr(jobs, "get_llm_client", lambda: llm)

    resp = client.post(
        "/documents",
        files={"file": ("a.pdf", SAMPLE.read_bytes())},
        headers={"X-Request-ID": "up-1"},
    )
    doc_id = str(uuid.UUID(resp.json()["id"]))
    worker = type("InProcessWorker", (JobContext, SimpleWorker), {})  # the real one forks
    worker([queue], connection=queue.connection).work(burst=True)

    lines = [line for line in log_lines() if line["logger"].startswith("hisaab_worker")]
    assert lines, "the job logged nothing"
    for line in lines:
        assert (line["document_id"], line["request_id"]) == (doc_id, "up-1"), line
        assert line["tier"] in ("cheap", "strong"), line

    by_message = {}
    for line in lines:
        by_message.setdefault(line["message"], []).append(line)
    (ocr,) = by_message["ocr done"]
    assert (ocr["step"], ocr["tier"], ocr["pages"]) == ("ocr", "cheap", 1)
    calls = by_message["model call"]
    assert [(c["step"], c["tier"], c["model"]) for c in calls] == [
        ("extract", "cheap", "fake-cheap"),
        ("cascade", "strong", "fake-strong"),
    ]
    assert all(c["cost_usd"] and c["input_tokens"] == 1500 for c in calls)
    (routed,) = by_message["routed"]
    assert (routed["step"], routed["status"]) == ("cascade", "needs_review")

    # RQ's own line about the job's outcome carries the job's context as well.
    (ok,) = [
        line for line in log_lines() if line["message"].endswith("Job OK (" + doc_id + "_cheap)")
    ]
    assert (ok["logger"], ok["document_id"], ok["tier"], ok["request_id"]) == (
        "rq.worker",
        doc_id,
        "cheap",
        "up-1",
    )


def test_a_failure_line_names_the_step_and_reason(
    session, store, uploaded_doc, llm, fake_provider, engine_factory, log_lines
) -> None:
    fake_provider.fail = True
    jobs.run_job(uploaded_doc.id, session, store, engine_factory(), llm)

    (failed,) = [line for line in log_lines() if line["message"] == "document failed"]
    assert (failed["level"], failed["step"], failed["document_id"]) == (
        "ERROR",
        "extract",
        str(uploaded_doc.id),
    )
    assert failed["reason"] == "LLMError: simulated provider outage"
    assert "LLMError" in failed["exc"]
