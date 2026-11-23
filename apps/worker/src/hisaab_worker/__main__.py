"""Run an RQ worker on the documents queue: `python -m hisaab_worker` (Linux only; RQ forks).

Shutdown: on SIGTERM (Kubernetes stopping the pod, or KEDA scaling down) RQ stops taking jobs,
lets the running one finish, then exits; the pod's terminationGracePeriodSeconds must outlast a
job. A worker killed outright leaves its job abandoned; another worker's registry cleanup puts
it back on the queue (hisaab_api.queue.JOB_RETRIES).
"""

from redis import Redis
from rq import Worker

from hisaab_api.queue import QUEUE_NAME
from hisaab_api.settings import get_settings
from hisaab_worker.probe import WORKER_TTL_S

# How often a worker runs RQ's registry cleanup, which requeues abandoned jobs. RQ's default
# is 10 minutes; a minute keeps a killed worker's document from stalling that long. The check
# runs between jobs, so a busy worker runs it on time and an idle one at its next wake-up
# (every WORKER_TTL_S - 15 s).
MAINTENANCE_INTERVAL_S = 60


def main() -> None:
    Worker(
        [QUEUE_NAME],
        connection=Redis.from_url(get_settings().redis_url),
        maintenance_interval=MAINTENANCE_INTERVAL_S,
        worker_ttl=WORKER_TTL_S,
    ).work()


if __name__ == "__main__":
    main()
