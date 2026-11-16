import uuid
from pathlib import Path

from hisaab_api.queue import PROCESS_DOCUMENT, enqueue_document, job_id

SAMPLE_PDF = Path(__file__).resolve().parents[4] / "eval" / "datasets" / "synthetic-v1" / "0001.pdf"


def test_upload_enqueues_cheap_tier_job(client, queue) -> None:
    resp = client.post("/documents", files={"file": ("a.pdf", SAMPLE_PDF.read_bytes())})
    doc_id = uuid.UUID(resp.json()["id"])

    assert queue.job_ids == [job_id(doc_id, "cheap")]
    job = queue.fetch_job(job_id(doc_id, "cheap"))
    assert job.func_name == PROCESS_DOCUMENT
    assert job.args == (str(doc_id),)


def test_enqueue_is_idempotent_while_pending(queue) -> None:
    doc_id = uuid.uuid4()
    first = enqueue_document(queue, doc_id)
    second = enqueue_document(queue, doc_id)
    assert first.id == second.id
    assert queue.count == 1
