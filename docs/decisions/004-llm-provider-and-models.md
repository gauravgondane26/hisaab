# 004: OpenAI as LLM provider; gpt-6-luna (cheap) and gpt-6.1-sol (strong)

**Context.** PLAN.md section 15 leaves the provider and models open; rule 7 says the client is provider-agnostic, and rule 8 says prices are config the user fills in. W1D6 needs one real adapter.

**Choice.**
- `LLM_PROVIDER=openai` (the user has an OpenAI key). An Anthropic adapter exists too and is selected by `LLM_PROVIDER=anthropic`; both sit behind `hisaab_worker.llm.LLMClient`.
- Cheap tier `gpt-6-luna`, strong tier `gpt-6.1-sol`, both set in `.env`. Standard prices per 1M tokens from developers.openai.com/api/docs/pricing on 2026-11-17: luna $0.10 input / $0.50 output / $0.01 cached read / $0.125 cache write; sol $2.00 / $10.00 / $0.10 / $2.50. The user entered them in `config/prices.yaml`.
- Structured outputs via `chat.completions.parse(response_format=LLMInvoice)` (strict JSON schema). The model returns values as printed and the worker normalizes them.

**Why.** Luna and Sol are the same generation with a 20x price gap, which gives the cascade a measurable cost difference without comparing against an outdated model. Astra ($10/$50) would make the strong baseline unrealistically expensive for invoice extraction.

**Notes.**
- OpenAI caches long prompts automatically and bills cache writes at 1.25x input (30-minute lifetime) in place of the input rate, and cache reads at 0.1x (0.05x for gpt-6.1-sol per the caching guide). `usage.prompt_tokens` includes both, so the adapter splits them out. The client refuses a call up front if any price it could need is missing, so spend is never unrecorded.
- `completion_tokens` includes reasoning tokens. gpt-6-luna used 400–2,300 output tokens per invoice, of which several hundred are reasoning.
- `model_signal` for the confidence score (W2D9): Chat Completions accepts `logprobs`, but whether these reasoning models return them is unverified. If they don't, use agreement across two cheap samples, as PLAN.md section 7 says. (Resolved: gpt-6-luna rejects logprobs, so decision 006 used two samples; decision 012 later dropped to one.)
- First real run (W1D6, synthetic-v1, 20 invoices): every attempt has a cost; $0.0123 total, $0.00062 mean per invoice, 9.5 s mean model latency.
