"""Shared integration fixtures: a real Postgres database, S3 bucket and Redis, all test-only.

Locally these need `make up`; without it the tests skip. CI sets REQUIRE_INTEGRATION=1 so a
missing service fails the run instead of silently skipping.
"""

import io
import json
import logging
import os
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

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
from hisaab_api.logs import JsonFormatter
from hisaab_api.main import app
from hisaab_api.queue import QUEUE_NAME, get_queue, get_redis
from hisaab_api.storage import ObjectStore, get_store
from hisaab_schemas.llm import LLMInvoice, LLMLineItem
from hisaab_schemas.ocr import OCRWord
from hisaab_worker.llm import (
    LLMClient,
    LLMError,
    ModelPrice,
    PriceTable,
    ProviderResponse,
    SpendLedger,
    TokenUsage,
)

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
    # A missing Redis fails the connect in 2 s, so the tests skip fast. Reads get 30 s: redis-py
    # 8 defaults to 5 s, and a busy machine (Docker builds, paging) answered slower than that,
    # failing tests with "Timeout reading from socket" (TD7; reproduced with CLIENT PAUSE 7000).
    conn = redis.Redis.from_url(TEST_REDIS_URL, socket_connect_timeout=2, socket_timeout=30)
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
        conn.execute(text("TRUNCATE documents, eval_runs CASCADE"))


@pytest.fixture
def client(engine, store, queue) -> Iterator[TestClient]:
    def _session() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_queue] = lambda: queue
    app.dependency_overrides[get_redis] = lambda: queue.connection
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def log_lines():
    """The log lines written during the test, parsed from the JSON the handler writes."""
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield lambda: [json.loads(line) for line in buf.getvalue().splitlines()]
    root.removeHandler(handler)
    root.setLevel(level)


# --- Fakes: an OCR engine and an LLM provider that never leave the machine ---

DATASET = Path(__file__).resolve().parent / "eval" / "datasets" / "synthetic-v1"


class FakeEngine:
    """Stands in for Tesseract; can crash on demand to simulate a worker killed mid-job."""

    name = "fake"

    def __init__(self, crash: bool = False) -> None:
        self.crash = crash
        self.calls = 0

    def read(self, image):
        self.calls += 1
        if self.crash:
            raise RuntimeError("simulated worker kill mid-job")
        return "INV/25-26/2009", [OCRWord(text="INV/25-26/2009", conf=95.0, bbox=(1, 2, 3, 4))]


def truth_as_printed(doc_id: str = "0002") -> LLMInvoice:
    """What a perfect model would return for a synthetic invoice: ground truth as strings."""
    t = json.loads((DATASET / f"{doc_id}.json").read_text(encoding="utf-8"))
    items = [LLMLineItem(**{k: str(v) for k, v in i.items()}) for i in t.pop("line_items")]
    return LLMInvoice(**{k: str(v) for k, v in t.items()}, line_items=items)


class FakeProvider:
    name = "fake"

    def __init__(self) -> None:
        self.calls = 0
        self.calls_by_model: dict[str, int] = {}
        self.fail = False  # every call fails
        self.fail_model: str | None = None  # only calls to this model fail
        self.error: Exception = LLMError("simulated provider outage")  # what failing raises
        self.output = truth_as_printed()
        self.outputs: dict[str, LLMInvoice] = {}  # per-model answers; default `output`

    def generate(self, *, model, system, user, schema, max_tokens):
        self.calls += 1
        self.calls_by_model[model] = self.calls_by_model.get(model, 0) + 1
        if self.fail or model == self.fail_model:
            raise self.error
        self.last_schema, self.last_system, self.last_user = schema, system, user
        usage = TokenUsage(input_tokens=1_500, output_tokens=600)
        answer = self.outputs.get(model, self.output)
        output = schema(**{f: getattr(answer, f) for f in schema.model_fields})
        return ProviderResponse(output, {"id": "msg_fake"}, usage, model)


class FakeRedis:
    """The Redis commands the spend ledger uses, in memory."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def get(self, key):
        return self.data.get(key)

    def incrby(self, key, amount):
        self.data[key] = self.data.get(key, 0) + amount

    def expire(self, key, seconds):
        pass

    def hincrby(self, key, field, amount):
        hash_ = self.data.setdefault(key, {})
        hash_[field] = hash_.get(field, 0) + amount

    def hgetall(self, key):
        return dict(self.data.get(key, {}))

    def sadd(self, key, *values):
        self.data.setdefault(key, set()).update(values)

    def smembers(self, key):
        return set(self.data.get(key, set()))


@pytest.fixture
def fake_provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def llm(fake_provider) -> LLMClient:
    # Made-up test prices; real prices live in config/prices.yaml.
    prices = PriceTable(
        {
            "fake-cheap": ModelPrice(Decimal("1"), Decimal("5")),
            "fake-strong": ModelPrice(Decimal("20"), Decimal("100")),
        }
    )
    return LLMClient(
        fake_provider,
        {"cheap": "fake-cheap", "strong": "fake-strong"},
        prices,
        SpendLedger(FakeRedis()),
        Decimal("1"),
    )


@pytest.fixture
def engine_factory():
    return FakeEngine
