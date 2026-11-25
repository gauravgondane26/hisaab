"""Run an RQ worker on the documents queue: `python -m hisaab_worker` (Linux only; RQ forks).

Shutdown: on SIGTERM (Kubernetes stopping the pod, or KEDA scaling down) RQ stops taking jobs,
lets the running one finish, then exits; the pod's terminationGracePeriodSeconds must outlast a
job. A worker killed outright leaves its job abandoned; another worker's registry cleanup puts
it back on the queue (hisaab_api.queue.JOB_RETRIES).

Retries: a job that hits a transient error asks RQ to run it again after a backoff
(hisaab_worker.jobs.BACKOFF_S). RQ keeps it in the scheduled registry until then, and the
scheduler, which one worker at a time runs under a lock, puts it back on the queue when due.
"""

from redis import Redis
from rq import Queue, Worker
from rq.job import Job

from hisaab_api.logs import configure_logging
from hisaab_api.queue import QUEUE_NAME
from hisaab_api.settings import get_settings
from hisaab_worker.jobs import job_log_context
from hisaab_worker.probe import WORKER_TTL_S

# How often a worker runs RQ's registry cleanup, which requeues abandoned jobs. RQ's default
# is 10 minutes; a minute keeps a killed worker's document from stalling that long. The check
# runs between jobs, so a busy worker runs it on time and an idle one at its next wake-up
# (every WORKER_TTL_S - 15 s).
MAINTENANCE_INTERVAL_S = 60


class JobContext:
    """Worker mixin: RQ's own lines about a job (its outcome, its result) carry the job's log
    context too. The line announcing the job comes before this and names the job id only."""

    def execute_job(self, job: Job, queue: Queue) -> None:
        with job_log_context(job):  # set before the fork, so the work horse inherits it
            super().execute_job(job, queue)  # type: ignore[misc]


class DocumentsWorker(JobContext, Worker):
    pass


def main() -> None:
    settings = get_settings()
    # Before the Worker exists: RQ adds its own plain-text handler only when none is set.
    configure_logging(settings.log_level)
    DocumentsWorker(
        [QUEUE_NAME],
        connection=Redis.from_url(settings.redis_url),
        maintenance_interval=MAINTENANCE_INTERVAL_S,
        worker_ttl=WORKER_TTL_S,
    ).work(with_scheduler=True)


if __name__ == "__main__":
    main()
