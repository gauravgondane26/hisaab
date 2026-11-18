# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Start here

`docs/PLAN.md` is the single source of truth. Read it fully before writing any code. This file only summarizes the parts that are easy to get wrong.

- `docs/roadmap.md` breaks each week into day-level sub-tasks. PLAN.md wins if they conflict.
- Work through PLAN.md section 12 (Build order) in order, one task at a time. A task is done only when its "Done when" line is true and tests pass.
- Tick the task's checkbox in PLAN.md and `roadmap.md` when done.

## Git workflow

- **One branch per feature.** A feature is one roadmap day (e.g. `W1D3`). Before starting it, branch off an up-to-date `main`: `git switch main && git switch -c w1d3-validators` (lowercase day ID + short slug).
- **Commits: at most one per sub-task.** A day with 8 sub-task checkboxes in `roadmap.md` gets at most 8 commits; fewer is better when sub-tasks are small or closely related (group them). Prefix messages with the day ID: `W1D3: GSTIN checksum validator`. Housekeeping never gets its own commit: ticking checkboxes, CLAUDE.md updates, decision records and small fixes found along the way go into the sub-task commit they belong to (or the last one).
- Never commit feature work directly to `main`. When the day's "Done when" holds, stop and let the user review the branch; merge to `main` (or open a PR if a remote exists) only after they approve.
- Section 2 decisions are locked. Do not reopen them. Section 15 open questions have defaults: use the default and record it in `docs/decisions/NNN-title.md` (context, choice, why).
- Stop and ask the user only at the gates in section 13 (Gate 1 at W2D14: does the cascade actually save cost? Gate 2 at W5: the KEDA kill-a-worker demo). Never force a savings number.
- Keep code minimal. Do not add libraries, abstractions or features the current task does not need.
- Use `DESIGN.md` (added by the user before W4) for all UI. No UI styling work before the W2D14 eval has produced numbers.

## Status

W1D1–W1D7 done (Week 1 complete); W2D0, W2D8, W2D8b, W2D9, W2D10, W2D11 done. Eval: `eval/runner` seeds a dataset as documents (status `done`, storage key `datasets/<name>/NNNN.pdf`) plus `eval_cases` (origin `seed`; scalar fields + `line_item_count` + `line_items_sum`), replays it through `pipeline.run_extraction` in memory with OCR cached in object storage, and writes only `eval_runs`/`eval_results` (never `extraction_attempts`/`final_fields`). Each result's `cost_usd` is that field's share of the document's model cost. Configs live in `eval/configs/` (`mode: single`, `tier`, `gstin_repair`); results are in `docs/results.md`. W2D0 (decision 005): `TesseractEngine` removes table lines before OCR by default (`preprocess="lines"`; the engine name, e.g. `tesseract-5.3.0+lines`, is stored in `ocr.json`, and the eval reuses cached OCR only from the same engine), and extraction repairs GSTIN look-alike characters with `hisaab_validators.gstin.repair_gstin` (repairs recorded in `raw_output.gstin_repairs`). W2D8: `jobs.extract_tier(session, doc, tier, store, llm, fields=...)` runs any tier, optionally for a subset of fields (strict subset schema from `hisaab_schemas.llm.subset_schema`, prompt version `extract-v1+fields`), idempotent per (document, tier); both baselines are in `docs/results.md`. W2D9 (decision 006): `run_extraction` scores every requested field with `hisaab_worker.confidence.score` (weights and samples per tier in `config/confidence.yaml`, path from `CONFIDENCE_PATH`); the cheap tier asks twice and `model_signal` is the two samples' agreement (gpt-6-luna rejects logprobs), the strong tier asks once (model_signal 0.5). The attempt's `cost_usd` covers both samples (second in `raw_output.second_sample`); `field_values.confidence` and `eval_results.confidence` (migration 0003) are written for every field, and `validator_passed` is True unless a validator touching the field failed. W2D10 (decision 007): after `extracted`, `jobs.cascade` rebuilds the cheap attempt from its rows (`load_attempt`; signals in `raw_output.signals`), picks fields with `hisaab_worker.cascade.escalation_notes` (failed validator, whole cross-field set, or confidence < `ESCALATION_THRESHOLD`), sends only those to the strong tier with prompt `extract-v1-escalate` (what was read and why it was flagged; notes in `raw_output.notes`), then `cascade.route` merges, re-validates and writes `final_fields` (`accepted_from_tier`, `needs_review`) and status `done`/`needs_review` in the same transaction as the strong attempt. The router is pure so the eval can reuse it. W2D11: `EvalConfig` `mode: cascade` takes `threshold` (`mode: single` takes `tier`); `eval.runner.run.extract` runs the worker's pure cascade in memory and `eval_results` records per-field `tier_used` and `needs_review` (migration 0004); the report adds escalation/review rates and "wrong and not flagged". Configs `cascade-0.6`…`0.9`. Datasets: `synthetic-v1` (tune on this), `synthetic-heldout` (bordered layout, varied styles; measure only, never tune on it), `external/kaggle-invoices` (third-party, OCR regression guard), and the gitignored `eval/datasets/private/` for real invoices, which must never be committed. LLM calls go through `hisaab_worker.llm.LLMClient` (provider adapters for OpenAI and Anthropic, chosen by `LLM_PROVIDER`; models from `CHEAP_MODEL`/`STRONG_MODEL`; prices only from `config/prices.yaml`; daily spend cap in Redis `llm:spend:<UTC date>`; refuses up front if a needed price is missing). Provider is OpenAI with gpt-6-luna / gpt-6.1-sol (decision 004). After OCR the job runs the cheap tier (`pipeline.run_extraction`, prompt `extract-v1` in `prompts.py`) and writes the attempt, field_values (with validator result and OCR bbox) and status `extracted` in one transaction. Tests use fakes from `apps/worker/tests/conftest.py`; never call a real provider in tests. `POST /documents` stores the file, inserts the row, and enqueues RQ job `<document_id>_cheap` (`hisaab_api.queue`); the worker (`apps/worker`, `python -m hisaab_worker`, Linux/Docker only since RQ forks) runs `hisaab_worker.jobs.process_document`. It locks the row, renders pages to `documents/<id>/pages/<n>.png`, OCRs them into `documents/<id>/ocr.json` and sets status `ocr_done` (decision 003). Job logic lives in `jobs.process(document_id, session, store, engine)` so tests inject a fake OCR engine. The worker imports models/db/storage/settings from `hisaab_api`. The API also has `GET /documents` and `GET /documents/{id}`; tables are defined in `apps/api/src/hisaab_api/models.py` and mirrored by Alembic migrations in `apps/api/alembic/versions/` (after changing models, `uv run alembic -c apps/api/alembic.ini revision --autogenerate -m ...` then review the file). API request/response models live in `hisaab_schemas.api`. uv workspace members: `apps/api`, `apps/worker`, `packages/schemas`, `packages/validators`. Dockerfiles copy `apps/api`, `apps/worker` and `packages/` whole and install one package with `uv sync --package`. Validators: `hisaab_validators.run_all(extraction, today)` returns `ValidationResult`s whose `fields` list every field checked, pass or fail; validators with missing inputs return nothing. The GSTIN checksum lives only in `hisaab_validators.gstin`; the generator imports it. `eval/` is not a workspace member: it runs from the repo root as the `eval` package (`python -m eval.generator`), with its deps in the `eval` dependency group. Docker images use `uv sync --no-default-groups` so eval/dev deps stay out. Keep this section current.

## Commands

Tooling: `uv` for Python 3.12, `pnpm` for the frontend. On this Windows machine `make` was installed via winget at `%LOCALAPPDATA%\Microsoft\WinGet\Links`; if it isn't on PATH in Git Bash, `export PATH="$PATH:$(cygpath "$LOCALAPPDATA")/Microsoft/WinGet/Links"`.

- `make up` / `make down`: docker-compose stack (Postgres 16 on host port **55432**, because native Postgres installs on this machine hold 5432 and 5433; Redis; RustFS object store + bucket init on :9000; API on :8000; RQ worker with Tesseract)
- Real LLM calls need `.env` (copy `.env.example`, set `LLM_API_KEY`); the worker container reads it via `env_file` and mounts `config/` read-only, so restart the worker after editing either. Never print or commit the key.
- `make migrate`: Alembic upgrade head against `DATABASE_URL` (defaults to the compose Postgres)
- `make test`: pytest then Vitest. `make lint`: ruff check, ruff format check, ESLint.
- Single Python test: `uv run pytest apps/api/tests/test_health.py::test_healthz`
- Integration tests (`apps/*/tests/integration/`, fixtures in the root `conftest.py`) use a separate `hisaab_test` database, `hisaab-test` bucket and Redis db 15, which they create and migrate themselves. Tesseract tests skip where the binary is missing (native Windows); CI installs it. They need `make up`; without it they skip locally. CI runs Postgres + RustFS as service containers and sets `REQUIRE_INTEGRATION=1` so they fail instead of skipping.
- Single web test: `cd apps/web && pnpm vitest run src/App.test.tsx -t "renders"`
- `make seed-data`: regenerates `eval/datasets/synthetic-v1` (seed 42, 20 invoices) inside the `generator` container. Output must be byte-identical to what's committed; `git status` should stay clean.
- Generator tests including PDF rendering: `docker compose run --rm generator pytest -q eval`. Natively on Windows, WeasyPrint can't load Pango, so PDF tests skip (CI installs Pango and runs them). See `docs/decisions/002-pdf-rendering-in-docker.md`.
- `make eval CONFIG=eval/configs/cheap-only.yaml`: runs the eval in the `eval` compose service (worker image + `eval/` mounted, needs `.env`), records the git SHA (`-dirty` if uncommitted changes), and prints the markdown report. Reprint a run: `docker compose run --rm eval python -m eval.runner report --run-id N`. The `eval` service bind-mounts `apps/` and `packages/` (never bakes code in) and `make eval` rebuilds, so evals always run the working tree; the OCR engine name carries a fingerprint of `preprocess.py` (cached OCR from other code is never reused) and each run records `ocr_engine` in its config and report. If eval numbers look wildly off, suspect stale code or cache first. Commit before a run you'll cite in `docs/results.md`.
- OCR recall (free, no model calls; checks true values appear in OCR text): `docker compose run --rm eval python -m eval.ocr_recall` (`--preprocess none` for raw Tesseract).
- `make kind-up` is a stub until W5; `make demo-k8s` comes in W5.

Local object storage is RustFS, not MinIO (MinIO images are no longer published; see `docs/decisions/001-local-object-storage.md`). Code must use only the S3 API.

## Architecture

Indian GST invoice extraction with a **validator-gated model cascade**: OCR (Tesseract) → cheap LLM extracts all fields → deterministic validators + per-field confidence → only failing or low-confidence fields escalate to a strong LLM → fields still uncertain go to human review → human corrections become `eval_cases`. An eval harness replays labeled data under configs (`cheap-only`, `strong-only`, `cascade-0.6`…`0.9`) and reports per-field accuracy, cost, escalation and review rates, plus a calibration table.

Layout: `apps/api` (FastAPI), `apps/worker` (RQ: OCR, extraction, validation, routing), `apps/web` (React/TS/Vite, TanStack Query), `packages/schemas` (Pydantic models are the source of truth; TS types are generated from them), `packages/validators` (pure functions), `eval/` (generator, runner, configs, datasets), `config/prices.yaml`, `deploy/` (Dockerfiles, Kustomize base + `local`/`cloud` overlays, KEDA ScaledObject).

Key specs live in PLAN.md: fields and normalization (section 6), validators including the GSTIN checksum algorithm (section 6), confidence formula (section 7), table schema (section 8), API surface (section 9).

## Invariants that must hold

- **Money is `Decimal`, never float.** Amounts quantized to 2 places; totals tolerance is ₹1.00.
- **Validators are test-first.** Write failing tests, then the code. Verify the GSTIN checksum against at least three known-valid GSTINs.
- **Idempotent jobs.** Job key is `(document_id, tier)`, enforced by a unique constraint on `extraction_attempts(document_id, tier)`. Workers must be safe to kill mid-job; a retry skips a finished attempt or redoes the unfinished step, never duplicates.
- **Eval isolation.** Eval runs call pipeline functions in memory and write only to `eval_*` tables, never to `extraction_attempts` or `final_fields`.
- **Provider-agnostic LLM client.** One `LLMClient` interface; provider and model names come from env (`LLM_PROVIDER`, `CHEAP_MODEL`, `STRONG_MODEL`). Never hardcode model names or prices.
- **Prices are config** in `config/prices.yaml`, filled in by the user. Never guess prices.
- **Spend cap.** `LLMClient` enforces `MAX_DAILY_SPEND_USD` and refuses calls once hit. Must exist (W1D6) before the first real model call.
- **Provenance.** Every attempt stores model, prompt version, cost, latency and raw output.
- **Confidence weights live in config**, not code.
- **No real data.** Only synthetic invoices (seeded generator) and clearly licensed public samples. No secrets in the repo; keep `.env.example` current.

## Dev tooling notes

- Ask the user before installing anything marked "ask first" in PLAN.md section 4. OmniRoute is a dev-only gateway: it must never appear in product code, architecture or README.
- Use the Vercel agent skills (`react-best-practices`, `composition-patterns`, `web-design-guidelines`) for frontend work; ignore `deploy-to-vercel`. The taste skill is only for the W8 demo page and README visuals.
