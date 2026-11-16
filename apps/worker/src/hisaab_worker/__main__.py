"""Run an RQ worker on the documents queue: `python -m hisaab_worker` (Linux only; RQ forks)."""

from redis import Redis
from rq import Worker

from hisaab_api.queue import QUEUE_NAME
from hisaab_api.settings import get_settings


def main() -> None:
    Worker([QUEUE_NAME], connection=Redis.from_url(get_settings().redis_url)).work()


if __name__ == "__main__":
    main()
