"""Provider-agnostic LLM client with a price table and a daily spend cap (PLAN.md rules 4, 7, 8).

Provider and model names come from config; prices come from config/prices.yaml. Nothing here
hardcodes a model or a price.
"""

import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import BaseModel

MILLION = Decimal(1_000_000)
MICRO = Decimal("0.000001")


class LLMError(Exception):
    pass


class SpendCapExceeded(LLMError):
    pass


class PriceMissing(LLMError):
    pass


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class ProviderResponse[T: BaseModel]:
    output: T
    raw: dict[str, Any]
    usage: TokenUsage
    model: str


@dataclass(frozen=True)
class LLMResult[T: BaseModel]:
    output: T
    raw: dict[str, Any]
    usage: TokenUsage
    model: str
    tier: str
    cost_usd: Decimal
    latency_ms: int


class LLMProvider(Protocol):
    name: str
    # Which cache token kinds this provider can report ("cache_read", "cache_write"). The client
    # refuses a call up front if the model's price for any of them is missing, because finding
    # out after the call would mean money spent that the ledger can't record.
    cache_kinds: tuple[str, ...]

    def generate[T: BaseModel](
        self, *, model: str, system: str, user: str, schema: type[T], max_tokens: int
    ) -> ProviderResponse[T]: ...


@dataclass(frozen=True)
class ModelPrice:
    input: Decimal
    output: Decimal
    cache_read: Decimal | None = None
    cache_write: Decimal | None = None


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


class PriceTable:
    def __init__(self, prices: dict[str, ModelPrice]) -> None:
        self._prices = prices

    @classmethod
    def load(cls, path: str | Path) -> "PriceTable":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        prices = {}
        for model, row in (data.get("models") or {}).items():
            row = row or {}
            if row.get("input") is None or row.get("output") is None:
                continue  # blank prices: refused until the user fills them in
            prices[model] = ModelPrice(
                _dec(row["input"]), _dec(row["output"]),
                _dec(row.get("cache_read")), _dec(row.get("cache_write")),
            )  # fmt: skip
        return cls(prices)

    def price(self, model: str, need: tuple[str, ...] = ()) -> ModelPrice:
        if model not in self._prices:
            raise PriceMissing(f"no input/output price for {model!r} in config/prices.yaml")
        p = self._prices[model]
        missing = [kind for kind in need if getattr(p, kind) is None]
        if missing:
            raise PriceMissing(f"{model!r} needs {', '.join(missing)} price(s) in prices.yaml")
        return p

    def cost(self, model: str, usage: TokenUsage) -> Decimal:
        p = self.price(model)
        total = usage.input_tokens * p.input + usage.output_tokens * p.output
        for tokens, price, name in (
            (usage.cache_read_tokens, p.cache_read, "cache_read"),
            (usage.cache_write_tokens, p.cache_write, "cache_write"),
        ):
            if tokens:
                if price is None:
                    raise PriceMissing(f"{model!r} used {name} tokens but has no {name} price")
                total += tokens * price
        return (total / MILLION).quantize(MICRO)


class Counter(Protocol):
    """The Redis commands the ledger needs; tests pass an in-memory stand-in."""

    def get(self, key: str) -> Any: ...
    def incrby(self, key: str, amount: int) -> Any: ...
    def expire(self, key: str, seconds: int) -> Any: ...


class SpendLedger:
    """Today's (UTC) LLM spend, kept in Redis as integer micro-dollars."""

    def __init__(self, redis: Counter) -> None:
        self._redis = redis

    @staticmethod
    def _key() -> str:
        return f"llm:spend:{datetime.now(UTC).date().isoformat()}"

    def spent_today(self) -> Decimal:
        return Decimal(int(self._redis.get(self._key()) or 0)) * MICRO

    def add(self, cost: Decimal) -> None:
        key = self._key()
        self._redis.incrby(key, int((cost / MICRO).to_integral_value()))
        self._redis.expire(key, 3 * 24 * 3600)


class LLMClient:
    def __init__(
        self,
        provider: LLMProvider,
        models: dict[str, str],
        prices: PriceTable,
        ledger: SpendLedger,
        daily_cap_usd: Decimal,
    ) -> None:
        self.provider = provider
        self.models = models
        self.prices = prices
        self.ledger = ledger
        self.daily_cap_usd = daily_cap_usd

    def model_for(self, tier: str) -> str:
        model = self.models.get(tier)
        if not model:
            raise LLMError(f"no model configured for tier {tier!r} (set CHEAP_MODEL/STRONG_MODEL)")
        return model

    def generate[T: BaseModel](
        self, tier: str, *, system: str, user: str, schema: type[T], max_tokens: int = 16000
    ) -> LLMResult[T]:
        model = self.model_for(tier)
        # Refuse before spending anything if any price this call could need is unknown.
        self.prices.price(model, need=getattr(self.provider, "cache_kinds", ()))
        spent = self.ledger.spent_today()
        if spent >= self.daily_cap_usd:
            raise SpendCapExceeded(
                f"today's LLM spend ${spent} has reached MAX_DAILY_SPEND_USD ${self.daily_cap_usd}"
            )

        start = time.perf_counter()
        resp = self.provider.generate(
            model=model, system=system, user=user, schema=schema, max_tokens=max_tokens
        )
        latency_ms = round((time.perf_counter() - start) * 1000)

        cost = self.prices.cost(model, resp.usage)
        self.ledger.add(cost)  # the money is spent even if the caller later rolls back
        return LLMResult(resp.output, resp.raw, resp.usage, resp.model, tier, cost, latency_ms)


class AnthropicProvider:
    """Claude via the official SDK; structured outputs (messages.parse) enforce the schema."""

    name = "anthropic"
    cache_kinds: tuple[str, ...] = ()  # we never set cache_control, so no cache tokens

    def __init__(self, api_key: str = "") -> None:
        import anthropic

        # Empty key: the SDK resolves ANTHROPIC_API_KEY or an `ant auth login` profile itself.
        self._client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

    def generate[T: BaseModel](
        self, *, model: str, system: str, user: str, schema: type[T], max_tokens: int
    ) -> ProviderResponse[T]:
        response = self._client.messages.parse(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=schema,
        )
        if response.stop_reason in ("refusal", "max_tokens"):
            raise LLMError(f"{model} stopped with {response.stop_reason}")
        if response.parsed_output is None:
            raise LLMError(f"{model} returned no parseable output")
        u = response.usage
        usage = TokenUsage(
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
        )
        raw = json.loads(response.to_json())  # JSON-safe copy for the attempt's raw_output
        return ProviderResponse(response.parsed_output, raw, usage, response.model)


class OpenAIProvider:
    """OpenAI via the official SDK; strict structured outputs (chat.completions.parse)."""

    name = "openai"
    # OpenAI caches long prompts automatically and bills reads and writes at their own rates.
    cache_kinds: tuple[str, ...] = ("cache_read", "cache_write")

    def __init__(self, api_key: str = "") -> None:
        import openai

        # Empty key: the SDK reads OPENAI_API_KEY itself.
        self._client = openai.OpenAI(api_key=api_key) if api_key else openai.OpenAI()

    def generate[T: BaseModel](
        self, *, model: str, system: str, user: str, schema: type[T], max_tokens: int
    ) -> ProviderResponse[T]:
        completion = self._client.chat.completions.parse(
            model=model,
            max_completion_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format=schema,
        )
        choice = completion.choices[0]
        if choice.message.refusal:
            raise LLMError(f"{model} refused: {choice.message.refusal}")
        if choice.message.parsed is None:
            raise LLMError(f"{model} returned no parseable output ({choice.finish_reason})")
        u = completion.usage
        details = u.prompt_tokens_details
        cached = (details.cached_tokens or 0) if details else 0
        written = (getattr(details, "cache_write_tokens", None) or 0) if details else 0
        usage = TokenUsage(
            # prompt_tokens includes cached tokens; split them out so each is priced once.
            input_tokens=u.prompt_tokens - cached - written,
            output_tokens=u.completion_tokens,  # includes any reasoning tokens
            cache_read_tokens=cached,
            cache_write_tokens=written,
        )
        # warnings=False: the SDK types `parsed` as None, so serializing our model would warn.
        raw = json.loads(completion.model_dump_json(warnings=False))
        return ProviderResponse(choice.message.parsed, raw, usage, completion.model)


PROVIDERS: dict[str, type] = {"anthropic": AnthropicProvider, "openai": OpenAIProvider}


def build_llm_client(settings: Any, redis: Counter) -> LLMClient:
    if settings.llm_provider not in PROVIDERS:
        known = sorted(PROVIDERS)
        raise LLMError(f"unknown LLM_PROVIDER {settings.llm_provider!r}; known: {known}")
    return LLMClient(
        provider=PROVIDERS[settings.llm_provider](settings.llm_api_key),
        models={"cheap": settings.cheap_model, "strong": settings.strong_model},
        prices=PriceTable.load(settings.prices_path),
        ledger=SpendLedger(redis),
        daily_cap_usd=settings.max_daily_spend_usd,
    )
