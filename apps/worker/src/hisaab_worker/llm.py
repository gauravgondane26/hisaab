"""Provider-agnostic LLM client with a price table and a daily spend cap (PLAN.md rules 4, 7, 8).

Provider and model names come from config; prices come from config/prices.yaml. Nothing here
hardcodes a model or a price.
"""

import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import BaseModel

from hisaab_api.spend import MICRO, spend_key, spent_on

log = logging.getLogger(__name__)

MILLION = Decimal(1_000_000)


class LLMError(Exception):
    pass


class SpendCapExceeded(LLMError):
    pass


class PriceMissing(LLMError):
    pass


class TransientLLMError(LLMError):
    """The provider couldn't answer for now (no connection, a timeout, rate limited, a server
    error), still after the SDK's own retries. Worth trying again later (decision 018)."""


def _transient(sdk: Any, exc: Exception) -> bool:
    """What the OpenAI and Anthropic SDKs retry themselves: no connection or a timeout, or
    HTTP 408, 409, 429 or 5xx."""
    if isinstance(exc, sdk.APIConnectionError):  # includes APITimeoutError
        return True
    return isinstance(exc, sdk.APIStatusError) and (
        exc.status_code in (408, 409, 429) or exc.status_code >= 500
    )


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class BilledCallError(LLMError):
    """The provider answered (and billed the tokens) but the answer is unusable: a refusal, a
    cut-off at the token limit, a content filter, or output that doesn't parse. The client
    records the cost before re-raising, so the ledger matches the provider's bill."""

    def __init__(self, message: str, usage: TokenUsage, model: str) -> None:
        super().__init__(message)
        self.usage = usage
        self.model = model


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
    def hincrby(self, key: str, field: str, amount: int) -> Any: ...
    def hgetall(self, key: str) -> Any: ...
    def sadd(self, key: str, *values: str) -> Any: ...
    def smembers(self, key: str) -> Any: ...


USAGE_FIELDS = ("calls", "failed_calls", *TokenUsage.__dataclass_fields__, "cost_micro")
KEEP_SECONDS = 35 * 24 * 3600  # long enough to compare with a monthly provider bill


class SpendLedger:
    """LLM spend per UTC day, kept in Redis as integer micro-dollars.

    `llm:spend:<date>` is the day's total (the spend cap reads it). Per model, the hash
    `llm:usage:<date>:<model>` counts calls, billed failed calls, tokens by kind and cost,
    so a day can be compared with the provider's usage dashboard model by model.
    """

    def __init__(self, redis: Counter) -> None:
        self._redis = redis

    @staticmethod
    def _today() -> str:
        return datetime.now(UTC).date().isoformat()

    def spent_today(self) -> Decimal:
        return self.spent_on(self._today())

    def spent_on(self, day: str) -> Decimal:
        return spent_on(self._redis, day)  # the key the API's GET /spend reads too

    def add(
        self,
        cost: Decimal,
        model: str | None = None,
        usage: TokenUsage | None = None,
        failed: bool = False,
    ) -> None:
        day = self._today()
        micro = int((cost / MICRO).to_integral_value())
        self._redis.incrby(spend_key(day), micro)
        self._redis.expire(spend_key(day), KEEP_SECONDS)
        if model is None:
            return
        key = f"llm:usage:{day}:{model}"
        counts = {"calls": 1, "failed_calls": int(failed), "cost_micro": micro}
        counts |= asdict(usage) if usage else {}
        for field, amount in counts.items():
            self._redis.hincrby(key, field, amount)
        self._redis.expire(key, KEEP_SECONDS)
        self._redis.sadd(f"llm:usage-models:{day}", model)
        self._redis.expire(f"llm:usage-models:{day}", KEEP_SECONDS)

    def usage_on(self, day: str) -> dict[str, dict[str, int]]:
        """{model: {calls, failed_calls, input_tokens, ..., cost_micro}} for one UTC day."""
        out = {}
        for model in sorted(_text(m) for m in self._redis.smembers(f"llm:usage-models:{day}")):
            raw = self._redis.hgetall(f"llm:usage:{day}:{model}")
            counts = {_text(k): int(v) for k, v in raw.items()}
            out[model] = {field: counts.get(field, 0) for field in USAGE_FIELDS}
        return out


def _text(value: str | bytes) -> str:
    return value.decode() if isinstance(value, bytes) else value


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
                f"daily LLM spend cap reached: ${spent:f} spent of ${self.daily_cap_usd:f} "
                "(MAX_DAILY_SPEND_USD); model calls resume at 00:00 UTC"
            )

        start = time.perf_counter()
        try:
            resp = self.provider.generate(
                model=model, system=system, user=user, schema=schema, max_tokens=max_tokens
            )
        except BilledCallError as exc:
            # Answered but unusable: the tokens are billed, so they go on the ledger too.
            cost = self.prices.cost(model, exc.usage)
            self.ledger.add(cost, model, exc.usage, failed=True)
            log.warning("model call billed but unusable", extra={"fields": {
                "model": model, "error": str(exc), "cost_usd": cost, **asdict(exc.usage),
            }})  # fmt: skip
            raise
        latency_ms = round((time.perf_counter() - start) * 1000)

        cost = self.prices.cost(model, resp.usage)
        # The money is spent even if the caller later rolls back. Usage is keyed by the
        # configured model name, which is what prices.yaml is keyed by.
        self.ledger.add(cost, model, resp.usage)
        log.info("model call", extra={"fields": {
            "model": model, "cost_usd": cost, "latency_ms": latency_ms, **asdict(resp.usage),
        }})  # fmt: skip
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
        import anthropic

        try:
            response = self._client.messages.parse(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
            )
        except anthropic.APIError as exc:
            if _transient(anthropic, exc):
                raise TransientLLMError(f"{model}: {exc}") from exc
            raise
        u = response.usage
        usage = TokenUsage(
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
        )
        if response.stop_reason in ("refusal", "max_tokens"):
            raise BilledCallError(f"{model} stopped with {response.stop_reason}", usage, model)
        if response.parsed_output is None:
            raise BilledCallError(f"{model} returned no parseable output", usage, model)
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
        import openai

        try:
            completion = self._client.chat.completions.parse(
                model=model,
                max_completion_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                response_format=schema,
            )
        except Exception as exc:
            if _transient(openai, exc):
                raise TransientLLMError(f"{model}: {exc}") from exc
            # The SDK raises on a length cut-off or a content filter, after the tokens were
            # billed; those exceptions carry the completion and its usage.
            billed = getattr(exc, "completion", None)
            if billed is None or getattr(billed, "usage", None) is None:
                raise
            raise BilledCallError(f"{model}: {exc}", _openai_usage(billed), model) from exc
        choice = completion.choices[0]
        usage = _openai_usage(completion)
        if choice.message.refusal:
            raise BilledCallError(f"{model} refused: {choice.message.refusal}", usage, model)
        if choice.message.parsed is None:
            reason = f"{model} returned no parseable output ({choice.finish_reason})"
            raise BilledCallError(reason, usage, model)
        # warnings=False: the SDK types `parsed` as None, so serializing our model would warn.
        raw = json.loads(completion.model_dump_json(warnings=False))
        return ProviderResponse(choice.message.parsed, raw, usage, completion.model)


def _openai_usage(completion: Any) -> TokenUsage:
    u = completion.usage
    details = u.prompt_tokens_details
    cached = (details.cached_tokens or 0) if details else 0
    written = (getattr(details, "cache_write_tokens", None) or 0) if details else 0
    return TokenUsage(
        # prompt_tokens includes cached tokens; split them out so each is priced once.
        input_tokens=u.prompt_tokens - cached - written,
        output_tokens=u.completion_tokens,  # includes any reasoning tokens
        cache_read_tokens=cached,
        cache_write_tokens=written,
    )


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
