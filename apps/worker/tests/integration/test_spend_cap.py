"""The spend cap end to end with a low limit (W7D45): the worker's LLM client and the API share
one Redis ledger. Past the cap, documents fail with a clear reason and GET /spend says so; once
the day turns, a retry finishes them without redoing finished steps."""

import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from conftest import FakeEngine
from hisaab_api.models import ExtractionAttempt
from hisaab_api.settings import get_settings
from hisaab_api.spend import spend_key
from hisaab_worker.jobs import run_job
from hisaab_worker.llm import LLMClient, SpendLedger

SAMPLE = Path(__file__).resolve().parents[4] / "eval" / "datasets" / "synthetic-v1" / "0002.pdf"
# Fake prices (root conftest): a cheap call costs $0.0045 and a strong one $0.09. The fake OCR
# holds only the invoice number, so each document escalates and ends needing review.
CHEAP, STRONG = Decimal("0.0045"), Decimal("0.09")


@pytest.fixture
def set_cap(llm, queue, monkeypatch):
    """Point the test client's ledger at the Redis the API reads, and set one cap for both."""
    llm.ledger = SpendLedger(queue.connection)

    def set_(cap: str) -> LLMClient:
        monkeypatch.setattr(get_settings(), "max_daily_spend_usd", Decimal(cap))
        llm.daily_cap_usd = Decimal(cap)
        return llm

    return set_


def upload(client) -> uuid.UUID:
    resp = client.post("/documents", files={"file": ("a.pdf", SAMPLE.read_bytes())})
    return uuid.UUID(resp.json()["id"])


def work(engine, store, llm, document_id: uuid.UUID) -> None:
    """What the worker does with the queued job, in its own session."""
    with Session(engine) as session:
        run_job(document_id, session, store, FakeEngine(), llm)


def new_day(client, queue) -> None:
    """The UTC day turns: the new day's ledger key starts at zero."""
    queue.connection.delete(spend_key(client.get("/spend").json()["day"]))


def test_documents_past_a_low_cap_fail_clearly_and_finish_after_the_reset(
    engine, session, store, client, queue, set_cap, fake_provider
) -> None:
    llm = set_cap("0.05")  # the cap is checked before each call: the first document passes it
    first, second = upload(client), upload(client)
    work(engine, store, llm, first)
    work(engine, store, llm, second)

    assert client.get(f"/documents/{first}").json()["status"] == "needs_review"
    failed = client.get(f"/documents/{second}").json()
    assert (failed["status"], failed["failed_step"], failed["failure_reason"]) == (
        "failed",
        "extract",
        "SpendCapExceeded: daily LLM spend cap reached: $0.094500 spent of $0.05 "
        "(MAX_DAILY_SPEND_USD); model calls resume at 00:00 UTC",
    )
    spend = client.get("/spend").json()
    assert (spend["spent_usd"], spend["cap_usd"], spend["capped"]) == ("0.094500", "0.05", True)

    new_day(client, queue)
    assert client.get("/spend").json()["capped"] is False
    calls = fake_provider.calls
    assert client.post(f"/documents/{second}/retry").status_code == 202
    work(engine, store, llm, second)

    assert client.get(f"/documents/{second}").json()["status"] == "needs_review"
    assert fake_provider.calls == calls + 2  # the cheap and the strong call, once each
    assert client.get("/spend").json()["spent_usd"] == f"{CHEAP + STRONG:.6f}"


def test_a_cap_reached_between_the_tiers_fails_at_cascade_and_keeps_the_cheap_attempt(
    engine, session, store, client, queue, set_cap, fake_provider
) -> None:
    llm = set_cap("0.004")  # below one cheap call: the strong call is refused
    doc = upload(client)
    work(engine, store, llm, doc)

    failed = client.get(f"/documents/{doc}").json()
    assert (failed["status"], failed["failed_step"]) == ("failed", "cascade")
    assert failed["failure_reason"].startswith("SpendCapExceeded: ")
    tiers = session.scalars(
        select(ExtractionAttempt.tier).where(ExtractionAttempt.document_id == doc)
    ).all()
    assert tiers == ["cheap"]

    new_day(client, queue)
    calls = fake_provider.calls
    assert client.post(f"/documents/{doc}/retry").json()["status"] == "extracted"
    work(engine, store, llm, doc)

    assert client.get(f"/documents/{doc}").json()["status"] == "needs_review"
    assert fake_provider.calls == calls + 1  # only the strong call; the cheap one is kept
