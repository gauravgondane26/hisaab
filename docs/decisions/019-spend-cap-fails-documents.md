# 019: The spend cap fails documents; GET /spend shows it

## Context

`LLMClient` refuses every model call once the UTC day's spend reaches `MAX_DAILY_SPEND_USD`
(rule 4, W1D6). Since decision 018 a refused call fails the document at `extract` or `cascade`
with `SpendCapExceeded` as the reason. The roadmap asks for jobs that pause or fail clearly
when the cap is hit, with the status visible in the API.

## Choices

- **Fail, don't pause.** The cap is the project's hard stop on spend. Pausing would hold every
  job past the cap and run the whole backlog when the day turns, spending the next day's
  budget before anyone looks; failing keeps each day's budget for fresh uploads and chosen
  retries (`POST /documents/{id}/retry`, W7D44), which resume at the failed step. Pausing
  would also need a `paused` status, a resume time per job and RQ retries that don't eat
  into the transient budget, for little gain at this scale. Documents that need no model call
  are unaffected: OCR still runs, so a retry after the reset starts at extraction.
- **Clear reason.** The refusal reads `daily LLM spend cap reached: $X spent of $Y
  (MAX_DAILY_SPEND_USD); model calls resume at 00:00 UTC`, stored as the document's
  `failure_reason` with the `SpendCapExceeded: ` prefix the UI can key on.
- **`GET /spend`** returns today's `spent_usd`, `cap_usd`, `capped` (`spent >= cap`, the
  client's own test) and `resets_at` (the next 00:00 UTC), for the UI's banner (W7D46). It
  reads the worker's ledger key, now defined once in `hisaab_api.spend` (`spend_key`,
  `spent_on`) and imported by `hisaab_worker.llm.SpendLedger`, as the queue name is shared.
- **Same cap on both sides.** Kubernetes already gives the API and worker one ConfigMap; in
  compose the API gets `MAX_DAILY_SPEND_USD` from `.env` by interpolation (not the whole
  file, which holds the model key).

## Limits

- The cap is checked before each call, so the call that crosses it completes: a day can end
  up to one call (two cheap samples, or one strong call) over the cap.
- After the reset, each failed document is retried one by one; there is no bulk retry.
- The kind cluster's Redis keeps its own ledger and cap (memory `kind-separate-spend-ledger`);
  each stack's `GET /spend` reports its own.
