from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import BaseModel

from conftest import FakeRedis
from hisaab_worker.llm import (
    BilledCallError,
    LLMClient,
    LLMError,
    ModelPrice,
    PriceMissing,
    PriceTable,
    ProviderResponse,
    SpendCapExceeded,
    SpendLedger,
    TokenUsage,
    TransientLLMError,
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


class FakeProvider:
    name = "fake"

    def __init__(self, usage: TokenUsage, billed_failure: bool = False) -> None:
        self.usage = usage
        self.calls = 0
        self.billed_failure = billed_failure

    def generate(self, *, model, system, user, schema, max_tokens):
        self.calls += 1
        if self.billed_failure:
            raise BilledCallError("cut off at the token limit", self.usage, model)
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
    with pytest.raises(SpendCapExceeded) as caught:
        c.generate("cheap", system="s", user="u", schema=Answer)
    assert provider.calls == 3
    assert str(caught.value) == (
        "daily LLM spend cap reached: $0.600000 spent of $0.50 (MAX_DAILY_SPEND_USD); "
        "model calls resume at 00:00 UTC"
    )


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


def _usage(prompt: int, completion: int):
    from types import SimpleNamespace

    details = SimpleNamespace(cached_tokens=0, cache_write_tokens=None)
    return SimpleNamespace(
        prompt_tokens=prompt, completion_tokens=completion, prompt_tokens_details=details
    )


def _openai_provider(parse):
    from types import SimpleNamespace

    from hisaab_worker.llm import OpenAIProvider

    provider = OpenAIProvider.__new__(OpenAIProvider)  # skip SDK client construction
    provider._client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(parse=parse))
    )
    return provider


def test_openai_refusal_raises_with_its_billed_usage() -> None:
    from types import SimpleNamespace

    refused = SimpleNamespace(
        choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal="no"))],
        usage=_usage(900, 12),
    )
    provider = _openai_provider(lambda **_: refused)
    with pytest.raises(BilledCallError) as caught:
        provider.generate(model="m", system="s", user="u", schema=Answer, max_tokens=5)
    assert caught.value.usage == TokenUsage(input_tokens=900, output_tokens=12)


def test_openai_length_cutoff_is_a_billed_failure() -> None:
    import openai
    from openai.types.chat import ChatCompletion

    completion = ChatCompletion.model_validate(
        {
            "id": "c",
            "object": "chat.completion",
            "created": 0,
            "model": "m",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "length",
                    "message": {"role": "assistant", "content": '{"value": "o'},
                }
            ],
            "usage": {"prompt_tokens": 1_000, "completion_tokens": 50, "total_tokens": 1_050},
        }
    )

    def parse(**_):
        raise openai.LengthFinishReasonError(completion=completion)

    with pytest.raises(BilledCallError) as caught:
        _openai_provider(parse).generate(
            model="m", system="s", user="u", schema=Answer, max_tokens=50
        )
    assert caught.value.usage == TokenUsage(input_tokens=1_000, output_tokens=50)


def test_openai_errors_without_a_completion_pass_through() -> None:
    def parse(**_):
        raise RuntimeError("connection reset")

    with pytest.raises(RuntimeError):
        _openai_provider(parse).generate(
            model="m", system="s", user="u", schema=Answer, max_tokens=5
        )


@pytest.mark.parametrize("sdk_name", ["openai", "anthropic"])
@pytest.mark.parametrize(
    ("status", "transient"),
    [(None, True), (408, True), (429, True), (503, True), (529, True), (400, False), (401, False)],
)
def test_errors_the_sdk_retries_come_out_transient(sdk_name, status, transient) -> None:
    """No connection (status None), a timeout, rate limits and server errors are worth a later
    retry; a bad request or a bad key is not, and passes through as the SDK raised it."""
    import importlib
    from types import SimpleNamespace

    import httpx

    from hisaab_worker.llm import AnthropicProvider

    sdk = importlib.import_module(sdk_name)
    request = httpx.Request("POST", "https://provider.invalid/v1")
    if status is None:
        error = sdk.APIConnectionError(request=request)
    else:
        response = httpx.Response(status, request=request)
        error = sdk.APIStatusError("provider said no", response=response, body=None)

    def parse(**_):
        raise error

    if sdk_name == "openai":
        provider = _openai_provider(parse)
    else:
        provider = AnthropicProvider.__new__(AnthropicProvider)  # skip SDK client construction
        provider._client = SimpleNamespace(messages=SimpleNamespace(parse=parse))

    expected = TransientLLMError if transient else type(error)
    with pytest.raises(expected) as caught:
        provider.generate(model="m", system="s", user="u", schema=Answer, max_tokens=5)
    assert caught.value is error or caught.value.__cause__ is error


def test_billed_failure_is_recorded_then_reraised() -> None:
    redis = FakeRedis()
    c = client(FakeProvider(TokenUsage(1_000, 200), billed_failure=True), redis=redis)
    with pytest.raises(BilledCallError):
        c.generate("cheap", system="s", user="u", schema=Answer)
    assert c.ledger.spent_today() == Decimal("0.002000")  # 1000*$1 + 200*$5 per million
    usage = c.ledger.usage_on(c.ledger._today())["cheap-test-model"]
    assert (usage["calls"], usage["failed_calls"]) == (1, 1)


def test_ledger_keeps_per_model_usage_per_day() -> None:
    redis = FakeRedis()
    c = client(FakeProvider(TokenUsage(1_000, 200, cache_read_tokens=500)), redis=redis)
    c.generate("cheap", system="s", user="u", schema=Answer)
    c.generate("cheap", system="s", user="u", schema=Answer)
    day = c.ledger._today()
    assert c.ledger.usage_on(day) == {
        "cheap-test-model": {
            "calls": 2,
            "failed_calls": 0,
            "input_tokens": 2_000,
            "output_tokens": 400,
            "cache_read_tokens": 1_000,
            "cache_write_tokens": 0,
            "cost_micro": 4_100,  # (1000*1 + 200*5 + 500*0.1) per million, twice
        }
    }
    assert c.ledger.spent_on(day) == Decimal("0.004100")
    assert c.ledger.usage_on("1999-01-01") == {}


def test_missing_cache_price_refused_before_call_when_provider_reports_cache() -> None:
    provider = FakeProvider(TokenUsage(1, 1))
    provider.cache_kinds = ("cache_read", "cache_write")
    c = client(provider)
    c.models["cheap"] = "no-cache-model"  # has input/output prices only
    with pytest.raises(PriceMissing, match="cache_read, cache_write"):
        c.generate("cheap", system="s", user="u", schema=Answer)
    assert provider.calls == 0
