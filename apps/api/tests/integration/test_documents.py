import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select

from hisaab_api.models import Document, ExtractionAttempt, FieldValue, FinalField
from hisaab_api.settings import get_settings

SAMPLE_PDF = Path(__file__).resolve().parents[4] / "eval" / "datasets" / "synthetic-v1" / "0001.pdf"


def upload(client, data: bytes, name: str = "invoice.pdf", content_type: str = "application/pdf"):
    return client.post("/documents", files={"file": (name, data, content_type)})


def test_upload_stores_file_and_creates_row(client, session, store) -> None:
    pdf = SAMPLE_PDF.read_bytes()
    resp = upload(client, pdf)
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "uploaded"

    doc = session.get(Document, uuid.UUID(body["id"]))
    assert doc is not None
    assert (doc.status, doc.content_type, doc.filename) == (
        "uploaded",
        "application/pdf",
        "invoice.pdf",
    )
    assert store.get(doc.storage_key) == pdf


def test_content_type_comes_from_bytes_not_header(client, session) -> None:
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    resp = upload(client, png, name="scan.pdf", content_type="application/pdf")
    assert resp.status_code == 201
    doc = session.get(Document, uuid.UUID(resp.json()["id"]))
    assert doc.content_type == "image/png"
    assert doc.storage_key.endswith(".png")


def test_rejects_unsupported_empty_and_oversized(client, session) -> None:
    assert upload(client, b"just text pretending").status_code == 415
    assert upload(client, b"").status_code == 400

    settings = get_settings()
    original = settings.max_upload_bytes
    settings.max_upload_bytes = 10
    try:
        assert upload(client, b"%PDF-" + b"x" * 20).status_code == 413
    finally:
        settings.max_upload_bytes = original

    assert session.scalar(select(func.count()).select_from(Document)) == 0


def test_list_newest_first_and_get_detail(client) -> None:
    first = upload(client, SAMPLE_PDF.read_bytes(), name="a.pdf").json()["id"]
    second = upload(client, SAMPLE_PDF.read_bytes(), name="b.pdf").json()["id"]

    listed = client.get("/documents").json()
    assert [d["id"] for d in listed] == [second, first]

    detail = client.get(f"/documents/{first}").json()
    assert detail["filename"] == "a.pdf"
    assert detail["status"] == "uploaded"
    assert detail["final_fields"] == []


def test_list_hides_eval_dataset_documents(client, session) -> None:
    # The eval runner seeds datasets as documents under datasets/<name>/ (eval/runner/seed.py).
    seeded = Document(
        storage_key="datasets/synthetic-v1/0001.pdf",
        filename="0001.pdf",
        content_type="application/pdf",
        status="done",
    )
    session.add(seeded)
    session.commit()
    uploaded = upload(client, SAMPLE_PDF.read_bytes()).json()["id"]

    listed = {d["id"] for d in client.get("/documents").json()}
    assert uploaded in listed
    assert str(seeded.id) not in listed
    assert client.get(f"/documents/{seeded.id}").status_code == 200


def _reviewed_document(session, status: str, fields: dict, age_minutes: int = 0) -> str:
    """A processed document. fields: name -> (accepted_from_tier, needs_review,
    {tier: confidence} for the attempts that read it)."""
    doc = Document(
        storage_key=f"documents/{uuid.uuid4()}/original.pdf",
        filename=f"{status}.pdf",
        content_type="application/pdf",
        status=status,
        created_at=datetime.now(UTC) - timedelta(minutes=age_minutes),
    )
    session.add(doc)
    session.flush()
    attempts: dict[str, ExtractionAttempt] = {}
    for name, (tier, review, confidences) in fields.items():
        for read_by, confidence in confidences.items():
            if read_by not in attempts:
                attempts[read_by] = ExtractionAttempt(
                    document_id=doc.id,
                    tier=read_by,
                    model="m",
                    prompt_version="p",
                    cost_usd=Decimal("0"),
                    latency_ms=1,
                    raw_output={},
                )
                session.add(attempts[read_by])
                session.flush()
            session.add(
                FieldValue(
                    attempt_id=attempts[read_by].id,
                    field_name=name,
                    value="v",
                    confidence=Decimal(confidence),
                )
            )
        session.add(
            FinalField(
                document_id=doc.id,
                field_name=name,
                value="v",
                accepted_from_tier=tier,
                needs_review=review,
            )
        )
    session.commit()
    return str(doc.id)


def test_list_counts_fields_and_takes_confidence_from_the_accepting_tier(client, session) -> None:
    doc = _reviewed_document(
        session,
        "needs_review",
        {
            "invoice_number": ("cheap", False, {"cheap": "0.9000"}),
            # Escalated: the strong tier's confidence counts, not the cheap one it replaced.
            "grand_total": ("strong", True, {"cheap": "0.2000", "strong": "0.4500"}),
            # Set by a human: no model confidence applies.
            "buyer_name": ("human", False, {"cheap": "0.1000"}),
        },
    )
    listed = {d["id"]: d for d in client.get("/documents").json()}
    assert listed[doc]["field_count"] == 3
    assert listed[doc]["review_count"] == 1
    assert listed[doc]["min_confidence"] == "0.4500"


def test_list_without_final_fields_has_zero_counts(client, session) -> None:
    uploaded = upload(client, SAMPLE_PDF.read_bytes()).json()["id"]
    listed = {d["id"]: d for d in client.get("/documents").json()}
    assert (listed[uploaded]["field_count"], listed[uploaded]["review_count"]) == (0, 0)
    assert listed[uploaded]["min_confidence"] is None


def test_list_puts_review_first_then_processing_then_lowest_confidence(client, session) -> None:
    session.execute(delete(Document))  # earlier client-only tests leave uploads behind
    session.commit()
    review_low = _reviewed_document(
        session, "needs_review", {"igst": ("cheap", True, {"cheap": "0.3"})}, 9
    )
    review_high = _reviewed_document(
        session, "needs_review", {"igst": ("cheap", True, {"cheap": "0.7"})}, 1
    )
    processing = _reviewed_document(session, "ocr_done", {}, 5)
    failed = _reviewed_document(session, "failed", {}, 8)
    done_low = _reviewed_document(session, "done", {"igst": ("cheap", False, {"cheap": "0.8"})}, 7)
    done_high = _reviewed_document(
        session, "done", {"igst": ("cheap", False, {"cheap": "0.95"})}, 0
    )
    done_human = _reviewed_document(
        session, "done", {"igst": ("human", False, {"cheap": "0.1"})}, 2
    )

    order = [d["id"] for d in client.get("/documents").json()]
    assert order == [review_low, review_high, processing, failed, done_low, done_high, done_human]


def test_get_unknown_document_is_404(client) -> None:
    assert client.get(f"/documents/{uuid.uuid4()}").status_code == 404
