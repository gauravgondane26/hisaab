"""Kubernetes probe for the RQ worker: `python -m hisaab_worker.probe` exits 0 while alive.

The worker has no HTTP port, so the probe asks Redis instead: alive means a worker started on
this host (the pod name) is registered and has sent a heartbeat within its TTL. RQ refreshes
the heartbeat every dequeue timeout (worker TTL - 15 s) while idle and every 30 s during a
job, and drops the registration on a clean exit, so a hung or dead main loop fails the probe
within a few minutes.
"""

import socket
import sys
from datetime import UTC, datetime, timedelta

from redis import Redis
from rq import Worker

from hisaab_api.settings import get_settings

# The worker's TTL (hisaab_worker.__main__ passes it to RQ). RQ's default is 420 s, and an
# idle worker blocks waiting for a job for TTL - 15 s before it next runs registry cleanup, the
# step that requeues abandoned jobs. At 60 s an idle worker wakes every 45 s.
WORKER_TTL_S = 60
# RQ keeps a worker's key for its TTL + 60 s after each heartbeat.
MAX_HEARTBEAT_AGE = timedelta(seconds=WORKER_TTL_S + 60)


def worker_alive(connection: Redis) -> bool:
    host = socket.gethostname()
    cutoff = datetime.now(UTC) - MAX_HEARTBEAT_AGE
    for worker in Worker.all(connection=connection):
        beat = worker.last_heartbeat
        if worker.hostname == host and beat and beat.replace(tzinfo=UTC) >= cutoff:
            return True
    return False


def main() -> int:
    connection = Redis.from_url(get_settings().redis_url, socket_timeout=5)
    try:
        return 0 if worker_alive(connection) else 1
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main())
