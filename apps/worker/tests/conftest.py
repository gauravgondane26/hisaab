"""Fakes for worker tests: an OCR engine and an LLM provider that never leave the machine."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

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

DATASET = Path(__file__).resolve().parents[3] / "eval" / "datasets" / "synthetic-v1"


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
        self.fail = False
        self.output = truth_as_printed()

    def generate(self, *, model, system, user, schema, max_tokens):
        self.calls += 1
        if self.fail:
            raise LLMError("simulated provider outage")
        usage = TokenUsage(input_tokens=1_500, output_tokens=600)
        return ProviderResponse(self.output, {"id": "msg_fake"}, usage, model)


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, int] = {}

    def get(self, key):
        return self.data.get(key)

    def incrby(self, key, amount):
        self.data[key] = self.data.get(key, 0) + amount

    def expire(self, key, seconds):
        pass


@pytest.fixture
def fake_provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def llm(fake_provider) -> LLMClient:
    # Made-up test prices; real prices live in config/prices.yaml.
    prices = PriceTable({"fake-cheap": ModelPrice(Decimal("1"), Decimal("5"))})
    return LLMClient(
        fake_provider, {"cheap": "fake-cheap"}, prices, SpendLedger(FakeRedis()), Decimal("1")
    )


@pytest.fixture
def engine_factory():
    return FakeEngine
