import uuid
from pathlib import Path

from sqlalchemy import func, select

from hisaab_api.models import Document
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


def test_get_unknown_document_is_404(client) -> None:
    assert client.get(f"/documents/{uuid.uuid4()}").status_code == 404
