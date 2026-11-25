"""Redis/RQ queue. Jobs are keyed on (document_id, tier) so each step is enqueued at most once."""

import uuid
from functools import lru_cache

from redis import Redis
from rq import Queue, Retry
from rq.job import Job, JobStatus

from hisaab_api.logs import current_context
from hisaab_api.settings import get_settings

QUEUE_NAME = "documents"
# Referenced by import path so the API never imports worker code.
PROCESS_DOCUMENT = "hisaab_worker.jobs.process_document"
PENDING = {JobStatus.QUEUED, JobStatus.STARTED, JobStatus.DEFERRED, JobStatus.SCHEDULED}
# A job whose worker was killed mid-run (a pod deleted, a node lost) is "abandoned": RQ puts it
# back on the queue only while it has retries left, else it fails and the document is stuck.
# Retrying is safe because process() resumes after its last committed step (decision 017).
# Errors inside the job don't use these: the job retries transient ones itself, with backoff,
# and marks the document failed for the rest (decision 018).
JOB_RETRIES = 2


def job_id(document_id: uuid.UUID, tier: str) -> str:
    return f"{document_id}_{tier}"  # RQ ids allow only [A-Za-z0-9_-]


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(get_settings().redis_url)


@lru_cache
def get_queue() -> Queue:
    return Queue(QUEUE_NAME, connection=get_redis())


def enqueue_document(queue: Queue, document_id: uuid.UUID, tier: str = "cheap") -> Job:
    """Enqueue processing unless the same (document, tier) job is already pending."""
    jid = job_id(document_id, tier)
    existing = queue.fetch_job(jid)
    if existing is not None:
        if existing.get_status() in PENDING:
            return existing
        # An earlier, ended run (a retry): RQ would save the new job over the old one's hash,
        # keeping fields the new job doesn't set, such as its count of transient retries.
        existing.delete()
    return queue.enqueue(
        PROCESS_DOCUMENT,
        str(document_id),
        job_id=jid,
        retry=Retry(max=JOB_RETRIES),
        # The request that queued the job: the worker's log lines carry its id too.
        meta={"request_id": current_context().get("request_id")},
    )


# Eval runs go to their own queue, worked by the eval-worker service (the only one with eval/).
EVAL_QUEUE = "eval"
RUN_EVAL = "eval.runner.jobs.run_config"


@lru_cache
def get_eval_queue() -> Queue:
    return Queue(EVAL_QUEUE, connection=get_redis())


def enqueue_eval(queue: Queue, config_name: str, dataset: str | None) -> Job:
    # A run takes minutes (RQ's default timeout is 3); keep its outcome a week for polling.
    return queue.enqueue(RUN_EVAL, config_name, dataset, job_timeout="1h", result_ttl=7 * 24 * 3600)
