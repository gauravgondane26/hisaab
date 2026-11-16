"""Shared integration fixtures: a real Postgres database, S3 bucket and Redis, all test-only.

Locally these need `make up`; without it the tests skip. CI sets REQUIRE_INTEGRATION=1 so a
missing service fails the run instead of silently skipping.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
import redis
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from rq import Queue
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from hisaab_api.db import get_session
from hisaab_api.main import app
from hisaab_api.queue import QUEUE_NAME, get_queue
from hisaab_api.storage import ObjectStore, get_store

ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql://hisaab:hisaab@localhost:55432/hisaab"
)
TEST_DB = "hisaab_test"
TEST_URL = ADMIN_URL.rsplit("/", 1)[0].replace("postgresql://", "postgresql+psycopg://", 1)
TEST_URL = f"{TEST_URL}/{TEST_DB}"
S3_ENDPOINT = os.environ.get("TEST_S3_ENDPOINT", "http://localhost:9000")
TEST_BUCKET = "hisaab-test"
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
ALEMBIC_INI = Path(__file__).resolve().parent / "apps" / "api" / "alembic.ini"


def _unavailable(reason: str) -> None:
    if os.environ.get("REQUIRE_INTEGRATION") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture(scope="session")
def engine():
    try:
        with psycopg.connect(ADMIN_URL, autocommit=True, connect_timeout=2) as conn:
            exists = conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DB,)
            ).fetchone()
            if not exists:
                conn.execute(f'CREATE DATABASE "{TEST_DB}"')
    except psycopg.OperationalError as exc:
        _unavailable(f"Postgres not reachable: {exc}")

    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", TEST_URL)
    command.upgrade(cfg, "head")
    eng = create_engine(TEST_URL)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def store() -> ObjectStore:
    s = ObjectStore(S3_ENDPOINT, TEST_BUCKET, "hisaab", "hisaab-secret")
    try:
        existing = {b["Name"] for b in s._s3.list_buckets()["Buckets"]}
        if TEST_BUCKET not in existing:
            s._s3.create_bucket(Bucket=TEST_BUCKET)
    except Exception as exc:  # botocore raises several unrelated types for "no server"
        _unavailable(f"object store not reachable: {exc}")
    return s


@pytest.fixture
def queue() -> Iterator[Queue]:
    conn = redis.Redis.from_url(TEST_REDIS_URL, socket_timeout=2)
    try:
        conn.ping()
    except redis.exceptions.ConnectionError as exc:
        _unavailable(f"Redis not reachable: {exc}")
    conn.flushdb()
    yield Queue(QUEUE_NAME, connection=conn)
    conn.flushdb()


@pytest.fixture
def session(engine) -> Iterator[Session]:
    with Session(engine) as s:
        yield s
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE documents CASCADE"))


@pytest.fixture
def client(engine, store, queue) -> Iterator[TestClient]:
    def _session() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_queue] = lambda: queue
    yield TestClient(app)
    app.dependency_overrides.clear()
