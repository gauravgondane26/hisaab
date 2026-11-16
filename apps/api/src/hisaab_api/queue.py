"""Redis/RQ queue. Jobs are keyed on (document_id, tier) so each step is enqueued at most once."""

import uuid
from functools import lru_cache

from redis import Redis
from rq import Queue
from rq.job import Job, JobStatus

from hisaab_api.settings import get_settings

QUEUE_NAME = "documents"
# Referenced by import path so the API never imports worker code.
PROCESS_DOCUMENT = "hisaab_worker.jobs.process_document"
PENDING = {JobStatus.QUEUED, JobStatus.STARTED, JobStatus.DEFERRED, JobStatus.SCHEDULED}


def job_id(document_id: uuid.UUID, tier: str) -> str:
    return f"{document_id}_{tier}"  # RQ ids allow only [A-Za-z0-9_-]


@lru_cache
def get_queue() -> Queue:
    return Queue(QUEUE_NAME, connection=Redis.from_url(get_settings().redis_url))


def enqueue_document(queue: Queue, document_id: uuid.UUID, tier: str = "cheap") -> Job:
    """Enqueue processing unless the same (document, tier) job is already pending."""
    jid = job_id(document_id, tier)
    existing = queue.fetch_job(jid)
    if existing is not None and existing.get_status() in PENDING:
        return existing
    return queue.enqueue(PROCESS_DOCUMENT, str(document_id), job_id=jid)
