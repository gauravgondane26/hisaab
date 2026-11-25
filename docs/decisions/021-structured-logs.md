# 021: Structured logs and request ids

## Context

The worker had three log calls and no handler configured, so its INFO lines were dropped and
its errors printed as bare text; the API logged only uvicorn's plain access line. Nothing tied
an upload to the job that processed it.

## Choices

- **JSON lines on stdout, standard library only** (`hisaab_api.logs`): one object per line with
  `ts`, `level`, `logger`, `message`, the context fields `request_id`, `document_id`, `tier` and
  `step` (always present, null where they don't apply), any `extra={"fields": {...}}`, and
  `exc` for a traceback. No logging library: `logging` plus a formatter is enough.
- **Context through contextvars** (`log_context(...)`). Handlers run in the caller's context,
  so the formatter reads it when it formats; nested blocks add to the outer ones.
- **API:** middleware keeps a caller's `X-Request-ID` if it looks like an id (64 chars of
  `[A-Za-z0-9._-]`), else makes one; echoes it on the response; logs one `request` line with
  method, path, status, duration and, for `/documents/{id}` paths, `document_id`. Health probes
  log at DEBUG. uvicorn's own loggers go through the same handler; its access log is off
  because the middleware's line replaces it.
- **Upload to worker:** `enqueue_document` stores the request id in the RQ job's `meta`;
  `job_log_context(job)` gives the job's lines that `request_id`, the `document_id` and the
  job's `tier` (from the job id `<document_id>_<tier>`); each step adds `step`, and a model call
  runs under its own tier. The worker class (`DocumentsWorker`) also wraps RQ's `execute_job`,
  so RQ's lines about a job's outcome carry the same context; only RQ's line announcing the job
  (before it starts) has none, and it names the job id.
- **What the worker logs:** `ocr done` (pages, ms), `model call` (model, tokens by kind, cost,
  latency; a billed unusable call as a warning), `extracted` (prompt, fields asked, cost),
  `routed` (status, escalated, to review), transient retries as warnings, and `document failed`
  with the step, the reason and the traceback.
- **Level** from `LOG_LEVEL` (default INFO).
- Alembic's `env.py` now keeps existing loggers (`disable_existing_loggers=False`): the tests
  migrate in-process, and Alembic's default config silenced every logger created before it.
  Migrations in production run in their own process either way.

## Limits

- The eval runner doesn't configure logging, so its INFO lines (model calls) stay quiet; its
  markdown report is what it prints.
