import uuid
from pathlib import Path

from rq.job import JobStatus
from rq.registry import StartedJobRegistry

from hisaab_api.queue import JOB_RETRIES, PROCESS_DOCUMENT, enqueue_document, job_id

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


def test_job_abandoned_by_a_killed_worker_is_requeued(queue) -> None:
    job = enqueue_document(queue, uuid.uuid4())
    assert job.retries_left == JOB_RETRIES

    # What a SIGKILLed worker leaves behind: the job popped, STARTED, and its entry in the
    # started registry past its heartbeat expiry (entries are "<job_id>:<execution_id>").
    queue.remove(job)
    job.set_status(JobStatus.STARTED)
    registry = StartedJobRegistry(queue=queue)
    queue.connection.zadd(registry.key, {f"{job.id}:dead-worker": 1})

    registry.cleanup()  # what any live worker's maintenance runs

    assert queue.job_ids == [job.id]
    job.refresh()
    assert job.get_status() == JobStatus.QUEUED
    assert job.retries_left == JOB_RETRIES - 1


def test_enqueue_after_an_ended_run_starts_a_fresh_job(queue) -> None:
    doc_id = uuid.uuid4()
    old = enqueue_document(queue, doc_id)
    # The first run is over and used its transient retries (W7D43); a retry (W7D44) enqueues
    # the same job id again.
    queue.remove(old)
    old.set_status(JobStatus.FINISHED)
    old.number_of_retries = 3
    old.save()

    new = enqueue_document(queue, doc_id)

    assert queue.job_ids == [new.id]
    fetched = queue.fetch_job(new.id)
    assert (fetched.number_of_retries, fetched.retries_left) == (None, JOB_RETRIES)
