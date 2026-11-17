from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import BaseModel

from hisaab_worker.llm import (
    LLMClient,
    LLMError,
    ModelPrice,
    PriceMissing,
    PriceTable,
    ProviderResponse,
    SpendCapExceeded,
    SpendLedger,
    TokenUsage,
)

# Made-up prices for tests only; real prices live in config/prices.yaml.
TEST_PRICES = PriceTable(
    {
        "cheap-test-model": ModelPrice(Decimal("1"), Decimal("5"), Decimal("0.1"), Decimal("1.25")),
        "no-cache-model": ModelPrice(Decimal("2"), Decimal("10")),
    }
)


class Answer(BaseModel):
    value: str


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, int] = {}

    def get(self, key):
        return self.data.get(key)

    def incrby(self, key, amount):
        self.data[key] = self.data.get(key, 0) + amount

    def expire(self, key, seconds):
        pass


class FakeProvider:
    name = "fake"

    def __init__(self, usage: TokenUsage) -> None:
        self.usage = usage
        self.calls = 0

    def generate(self, *, model, system, user, schema, max_tokens):
        self.calls += 1
        return ProviderResponse(schema(value="ok"), {"id": "msg_fake"}, self.usage, model)


def client(provider, cap="1.00", redis=None) -> LLMClient:
    return LLMClient(
        provider,
        {"cheap": "cheap-test-model", "strong": ""},
        TEST_PRICES,
        SpendLedger(redis or FakeRedis()),
        Decimal(cap),
    )


def test_cost_from_usage_and_price_table() -> None:
    usage = TokenUsage(input_tokens=2_000, output_tokens=400, cache_read_tokens=1_000)
    # 2000*1 + 400*5 + 1000*0.1 = 4100 per million
    assert TEST_PRICES.cost("cheap-test-model", usage) == Decimal("0.004100")


def test_cache_tokens_without_cache_price_is_refused() -> None:
    with pytest.raises(PriceMissing):
        TEST_PRICES.cost("no-cache-model", TokenUsage(10, 10, cache_read_tokens=5))


def test_price_table_skips_blank_prices(tmp_path: Path) -> None:
    path = tmp_path / "prices.yaml"
    path.write_text(
        "models:\n  a:\n    input: 0.5\n    output: 2\n  b:\n    input:\n    output:\n",
        encoding="utf-8",
    )
    table = PriceTable.load(path)
    assert table.price("a") == ModelPrice(Decimal("0.5"), Decimal("2"))
    with pytest.raises(PriceMissing):
        table.price("b")


def test_committed_price_template_has_no_guessed_prices() -> None:
    template = Path(__file__).resolve().parents[3] / "config" / "prices.yaml"
    with pytest.raises(PriceMissing):
        PriceTable.load(template).price("claude-haiku-5-5")


def test_generate_records_cost_latency_and_spend() -> None:
    redis = FakeRedis()
    c = client(FakeProvider(TokenUsage(1_000, 200)), redis=redis)
    result = c.generate("cheap", system="s", user="u", schema=Answer)
    assert result.output == Answer(value="ok")
    assert result.cost_usd == Decimal("0.002000")
    assert result.model == "cheap-test-model"
    assert result.latency_ms >= 0
    assert c.ledger.spent_today() == Decimal("0.002000")


def test_spend_cap_refuses_calls_once_reached() -> None:
    provider = FakeProvider(TokenUsage(100_000, 20_000))  # $0.20 per call
    c = client(provider, cap="0.50")
    for _ in range(3):  # 0.20, 0.40, 0.60: the third call starts below the cap
        c.generate("cheap", system="s", user="u", schema=Answer)
    with pytest.raises(SpendCapExceeded):
        c.generate("cheap", system="s", user="u", schema=Answer)
    assert provider.calls == 3


def test_unknown_price_or_tier_refused_before_any_call() -> None:
    provider = FakeProvider(TokenUsage(1, 1))
    c = client(provider)
    with pytest.raises(LLMError):
        c.generate("strong", system="s", user="u", schema=Answer)  # no strong model set
    c.models["cheap"] = "unpriced-model"
    with pytest.raises(PriceMissing):
        c.generate("cheap", system="s", user="u", schema=Answer)
    assert provider.calls == 0


def test_openai_provider_maps_parsed_output_and_splits_cached_tokens() -> None:
    from types import SimpleNamespace

    from hisaab_worker.llm import OpenAIProvider

    completion = SimpleNamespace(
        model="openai-test-model",
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(refusal=None, parsed=Answer(value="ok")),
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=1_000,
            completion_tokens=300,
            prompt_tokens_details=SimpleNamespace(cached_tokens=400, cache_write_tokens=None),
        ),
        model_dump_json=lambda **_: '{"id": "chatcmpl_test"}',
    )
    seen = {}

    def parse(**kwargs):
        seen.update(kwargs)
        return completion

    provider = OpenAIProvider.__new__(OpenAIProvider)  # skip SDK client construction
    provider._client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(parse=parse))
    )
    resp = provider.generate(
        model="openai-test-model", system="sys", user="usr", schema=Answer, max_tokens=50
    )

    assert resp.output == Answer(value="ok")
    assert resp.usage == TokenUsage(input_tokens=600, output_tokens=300, cache_read_tokens=400)
    assert resp.raw == {"id": "chatcmpl_test"}
    assert seen["response_format"] is Answer
    assert seen["messages"][0] == {"role": "system", "content": "sys"}


def test_openai_refusal_raises() -> None:
    from types import SimpleNamespace

    from hisaab_worker.llm import OpenAIProvider

    refused = SimpleNamespace(
        choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal="no"))]
    )
    provider = OpenAIProvider.__new__(OpenAIProvider)
    provider._client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(parse=lambda **_: refused))
    )
    with pytest.raises(LLMError):
        provider.generate(model="m", system="s", user="u", schema=Answer, max_tokens=5)


def test_missing_cache_price_refused_before_call_when_provider_reports_cache() -> None:
    provider = FakeProvider(TokenUsage(1, 1))
    provider.cache_kinds = ("cache_read", "cache_write")
    c = client(provider)
    c.models["cheap"] = "no-cache-model"  # has input/output prices only
    with pytest.raises(PriceMissing, match="cache_read, cache_write"):
        c.generate("cheap", system="s", user="u", schema=Answer)
    assert provider.calls == 0
