# 008: Cost accounting: what we record, the gaps we closed, and how it's checked against the bill

**Context.** PLAN.md W2D12: costs computed from `config/prices.yaml` must match the provider's usage dashboard within a few percent, or no cost number in `docs/results.md` can be trusted.

**What is recorded.**
1. **Spend ledger** (Redis, `llm:spend:<UTC date>`, micro-dollars): every priced call through `LLMClient`, from the worker and from evals. It is what the daily cap reads, and it's the number to compare with the bill.
2. **Per-model usage** (new, `llm:usage:<UTC date>:<model>`): calls, billed failed calls, input / cached input / cache-write / output tokens, and cost. These line up with the columns of the provider's usage page, model by model. Kept 35 days.
3. **Saved costs** in Postgres: `extraction_attempts.cost_usd` (both samples when two are taken) and `eval_runs.total_cost_usd`, now with `eval_runs.cost_by_tier` (cheap vs strong). The eval report prints the split.

`make usage DATE=YYYY-MM-DD` prints all three for one UTC day.

**Gaps found and closed.** A call the provider answered but we couldn't use was billed but never reached the ledger: an OpenAI refusal, a response cut off at the token limit or stopped by the content filter (the SDK raises `LengthFinishReasonError` / `ContentFilterFinishReasonError` carrying the billed completion), or output with nothing to parse; likewise Anthropic `refusal` / `max_tokens`. Providers now raise `BilledCallError` with the usage, and `LLMClient` adds the cost to the ledger (counted as a billed failure) before re-raising. None of these happened in the runs so far, so no past number changes.

**Gaps that remain, by design.**
- The OpenAI SDK retries failed requests itself (2 retries on 429, 5xx and connection errors). Failed requests aren't billed, so this doesn't matter, unless a request times out on our side after the provider finished it (the SDK's timeout is 10 minutes; our calls take seconds).
- Calls made outside `LLMClient` aren't on the ledger. There was one: the logprobs probe of 2026-11-17 (decision 006), rejected with a 400 before any tokens were billed.
- If a price in `prices.yaml` is wrong, the token counts will match the dashboard but the dollars won't. That's why the comparison looks at both.

**Internal reconciliation** (ledger vs costs saved in Postgres):

| UTC day | Ledger | Saved in Postgres | Billed, not saved |
| --- | --- | --- | --- |
| 2026-11-17 | $0.447786 | $0.378571 | $0.069215: eval runs 6–9 (deleted, see `docs/results.md`) and earlier experiments |
| 2026-11-18 (to run 17) | $0.209072 | $0.209072 | $0.000000 |

**Comparison with the provider's bill: pending.** The API key in `.env` can't read OpenAI's usage or costs API (`403: Missing scopes: api.usage.read`), so the comparison has to be made on the dashboard by hand. Per-model token counts started in W2D12, so the token-level comparison starts with the first day after this change; for 2026-11-17 and 2026-11-18 only daily dollars can be compared. Until it's done, the W2D12 "Done when" isn't met and cost numbers in `docs/results.md` are internally consistent but not yet confirmed against the bill. (Still pending at W8D54, 2026-11-26.)
