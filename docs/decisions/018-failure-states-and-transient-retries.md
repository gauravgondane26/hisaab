# 018: Failure states and transient retries

## Context

Until W7D43 an error in the documents job left the document at its last good status
(`uploaded`, `ocr_done` or `extracted`); only RQ's failed registry knew why. Decision 017's
`Retry(max=2)` retried every exception twice, at once, including ones that can't pass (a
corrupt PDF, a refusal), and nothing ever set status `failed`.

## Choices

- **Record the failure on the document.** `documents.failed_step` (`ocr`, `extract`,
  `cascade`: the step that starts from the status the document was in) and
  `failure_reason` (the exception as `Type: message`, cut at 1000 characters), set with
  status `failed` in one commit (migration 0008). Steps already committed stay, so a retry
  (W7D44) can resume at `failed_step` instead of starting over. The mapping from status to
  step lives in `hisaab_api.models.PIPELINE_STEPS` so the API can invert it.
- **Fail at once unless the error is transient.** `hisaab_worker.jobs.TRANSIENT_ERRORS`:
  - the model provider unreachable, timing out, rate limited or returning 5xx (the cases
    the OpenAI and Anthropic SDKs retry themselves: no connection, 408, 409, 429, 5xx);
    the provider adapters raise these as `TransientLLMError` once the SDK's retries are used;
  - a lost connection or timeout talking to object storage (`storage.TRANSIENT_ERRORS`,
    after boto3's retries), Postgres (`OperationalError`) or Redis;
  - RQ's job timeout (180 s), which a hanging model call hits before the SDK's 600 s timeout.

  Everything else fails the document on the first try: a corrupt PDF, an OCR error, a
  refusal or unusable answer (`BilledCallError`), a missing price, a bug. Retrying those
  costs time or money and changes nothing. Unknown errors are not transient by default.
- **The spend cap fails the document for now.** `SpendCapExceeded` won't clear until the UTC
  day turns, so it is not retried with backoff; the reason says the cap was reached. W7D45
  decides between pausing until the reset and failing (decided in 019: fail).
- **Backoff through RQ, without touching kill recovery.** On a transient error with retries
  left, the job *returns* `Retry(max=3, interval=[30, 120, 300])`. RQ 3 counts these in
  `number_of_retries` and puts the job in the scheduled registry until the wait is over;
  the scheduler (`Worker.work(with_scheduler=True)`, one worker at a time holds its lock)
  enqueues it again. The last try (the fourth) marks the document failed with
  `after 4 tries: ...`. The job returns normally in both cases, so RQ shows it finished;
  the document is where its state lives. This is separate from 017's enqueue-time
  `Retry(max=2)`, which now covers only a worker killed mid-job (and errors that escape the
  job, such as the database being down while recording the failure); those requeue at once,
  so the measured kill recovery is unchanged.
- The worker's `rq` floor is 3.0, the version whose handling of a returned `Retry` was
  verified (`test_rq_runs_the_retry_after_the_backoff` runs the job in a real RQ worker).

## Limits

- A transient error after a billed model call but before its transaction commits (Postgres
  dropping the connection, say) pays for that call again on the retry, as in 017.
- If the worker holding the scheduler lock dies, the lock expires after 61 s and another
  worker takes it at its next maintenance run (every 60 s), so a due retry can wait up to
  about two minutes longer.
- A job abandoned on its last enqueue-time retry still ends in RQ's failed registry with
  the document at its last status, not `failed`. W7D44's retry endpoint can restart it.
