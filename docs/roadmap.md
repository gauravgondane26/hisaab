# Hisaab: Roadmap

Task-level breakdown of PLAN.md section 12. PLAN.md stays the source of truth: if the two disagree, PLAN.md wins and this file gets fixed.

- Each day is a feature with its own branch (e.g. `w1d3-validators`). Weeks 1 and 2 keep the IDs from PLAN.md; weeks 3 to 8 continue the same numbering.
- Sub-tasks are checklist items inside a day. A day gets at most one commit per sub-task (group small or related ones), prefixed with the day ID (`W1D3: GSTIN checksum validator`). See the Git workflow section of CLAUDE.md. The day is done only when its **Done when** line is true and tests pass.
- Tick boxes here and the matching box in PLAN.md section 12 together.
- 🚦 marks a gate (PLAN.md section 13). Stop and report to the user there.

---

## Week 1: foundation and a cheap-only baseline

### W1D1: Monorepo skeleton

- [x] Create the folder layout from PLAN.md section 5 (`apps/`, `packages/`, `eval/`, `config/`, `deploy/`, `docs/decisions/`)
- [x] `uv` workspace at the root with `apps/api`, `apps/worker`, `packages/schemas`, `packages/validators`, `eval` as members; ruff + pytest configured
- [x] `apps/web` scaffolded with Vite (React + TS) via `pnpm`; ESLint + Vitest with one smoke test
- [x] FastAPI app with `GET /healthz` and `GET /readyz` (readyz checks Postgres and Redis), plus pytest for both
- [x] `docker-compose.yml`: Postgres 16, Redis, S3-compatible store (RustFS, see decision 001; bucket auto-created), api
- [x] `.env.example` with every variable from PLAN.md section 5; `.env` gitignored
- [x] `Makefile` with `up`, `down`, `test` (other targets stubbed with a "not yet" message)
- [x] CI workflow: ruff, pytest, ESLint, Vitest
- [ ] Dev tooling from PLAN.md section 4: Ponytail, Vercel agent skills (ask before OmniRoute) — left to the user (Claude Code `/plugin` and `npx skills` installs)
- [x] Decision records for anything chosen on the day (e.g. `001-monorepo-layout.md`)

**Done when:** `make up` starts everything and CI is green.

### W1D2: Synthetic invoice generator v1

- [x] `eval/generator` package: Faker `en_IN`, one seeded `random.Random` passed everywhere (no global randomness)
- [x] GSTIN generator using the section 6 checksum (shared with or tested against `packages/validators` once it exists)
- [x] Invoice model: seller/buyer, intra-state vs inter-state tax (CGST+SGST or IGST), 1 to 10 line items with HSN/SAC, `Decimal` amounts, round-off
- [x] 3 HTML templates (different layouts, date formats, number formatting)
- [x] PDF rendering with WeasyPrint (pin fonts so output is byte-stable)
- [x] Ground-truth JSON beside each PDF matching the `packages/schemas` extraction schema
- [x] CLI: `python -m eval.generator --seed N --count 20 --out eval/datasets/synthetic-v1`; wire to `make seed-data`
- [x] Test: same seed twice produces identical ground truth and identical PDF hashes

**Done when:** 20 labeled PDFs regenerate identically from a seed.

### W1D3: Validators (test-first)

- [x] `ValidationResult` type: `passed`, `reason`, `fields` (implicated field names)
- [x] Normalizers with tests first: amounts, dates (DD/MM/YYYY, DD-MM-YYYY, DD Mon YYYY), GSTIN, names
- [x] GSTIN format + checksum: failing tests first, including at least 3 known-valid GSTINs and invalid cases (bad length, bad state code, bad PAN pattern, missing `Z`, wrong check char)
- [x] Tax consistency (same state → CGST = SGST, IGST 0; different state → IGST only)
- [x] Totals (line items sum to `taxable_total`; components sum to `grand_total`; ₹1.00 tolerance, boundary tests at 1.00 and 1.01)
- [x] Dates (valid calendar date, not in the future; inject "today" for testability)
- [x] Required fields
- [x] `run_all(extraction) -> list[ValidationResult]`

**Done when:** 30 or more unit tests pass, including known-valid and known-invalid GSTINs.

### W1D4: Migrations and upload

- [x] SQLAlchemy 2.x models + Alembic setup; `make migrate`
- [x] Migration: `documents`, `extraction_attempts` (unique on `document_id, tier`), `field_values`, `final_fields`
- [x] S3 client wrapper (RustFS locally, see decision 001) configured from env
- [x] `POST /documents`: validate file type/size, store object, create `documents` row with status `uploaded`, return id
- [x] `GET /documents` and `GET /documents/{id}` (basic version)
- [x] Integration test against compose Postgres + RustFS

**Done when:** a curl upload creates a stored file and a document row.

### W1D5: Queue, worker, OCR

- [x] RQ setup; `POST /documents` enqueues a job with id derived from `(document_id, tier)`
- [x] `apps/worker` entrypoint and compose service (Tesseract in the image; PDFs render with pypdfium2, so no poppler)
- [x] Render PDF pages to PNG server-side and store them in object storage
- [x] `OCREngine` interface + Tesseract implementation returning text and word-level bounding boxes
- [x] Persist OCR output; status → `ocr_done`
- [x] Idempotency: job checks for finished work before starting; safe to re-run after a mid-job kill
- [x] Test: run the same job twice, assert no duplicate rows

**Done when:** an uploaded document reaches `ocr_done`, and a retried job writes no duplicate.

### W1D6: LLM client and cheap-tier extraction

- [x] `config/prices.yaml` template (user fills real prices; never guessed)
- [x] `LLMClient` interface + one provider adapter selected by `LLM_PROVIDER`; models from `CHEAP_MODEL`/`STRONG_MODEL`
- [x] Cost calculation from token usage × `prices.yaml`
- [x] Spend cap: track daily spend (Redis or Postgres), refuse calls once `MAX_DAILY_SPEND_USD` is hit; tests with a fake provider
- [x] Strict Pydantic extraction schema in `packages/schemas`; versioned prompt (`prompt_version`)
- [x] Cheap-tier step: call model, write `extraction_attempt` (model, prompt version, cost, latency, raw output) and `field_value` rows
- [x] Bounding-box matching: map each extracted value back to OCR words
- [x] Status → `extracted`; decision records for chosen models and provider

**Done when:** all 20 documents process end to end with a cost on every attempt.

### W1D7: First eval run

- [x] Migration: `eval_cases`, `eval_runs`, `eval_results`
- [x] Seed `eval_cases` from generator ground truth (origin `seed`)
- [x] `eval/runner`: load config YAML, run pipeline functions in memory, write only to `eval_*` tables
- [x] Scoring: normalized exact match per scalar field, line item count, sum check, document-level accuracy, cost per document
- [x] `eval/configs/cheap-only.yaml`; `make eval CONFIG=...`
- [x] Record `git_sha` on each run
- [x] Write the per-field baseline table into `docs/results.md`

**Done when:** a per-field baseline table exists in the repo.

---

## Week 2: strong tier and the cascade

### W2D0: OCR quality (added after the W1D7 baseline)

The W1D7 baseline showed OCR, not the model, caps accuracy: Tesseract loses the bordered `classic` table and totals box, and confuses look-alike GSTIN characters. Fix it before W2D8 so the cascade comparison measures models, not OCR.

- [x] OCR recall metric (`eval/ocr_recall.py`, no model calls), external sample (8 Kaggle invoices, ODbL/DbCL, regression guard), gitignored `eval/datasets/private/` for real invoices
- [x] Table-line removal before Tesseract, tuned on `synthetic-v1` only
- [x] Held-out bordered-table set with varied border styles, measured once at the end
- [x] GSTIN checksum repair (position-aware look-alike fixes, accepted only if exactly one candidate passes the checksum), behind a config switch
- [x] Re-run `cheap-only` with and without GSTIN repair; update `docs/results.md`
- [x] Decision record

**Done when:** `classic` accuracy improves clearly on `synthetic-v1` and the held-out set, `modern`/`compact`/Kaggle don't regress, and the GSTIN repair's effect is measured separately.

### W2D8: Strong tier

- [x] Strong-tier step behind the same `LLMClient`, writing an attempt with tier `strong`
- [x] Support extracting a subset of fields (needed for escalation later)
- [x] `eval/configs/strong-only.yaml`; run it

**Done when:** both baselines are stored in `eval_runs`.

### W2D8b: OCR reading order (added after the W2D8 baselines)

W2D8 showed cheap and strong tiers miss exactly the same fields, because the misses are in the OCR text: some bordered tables are read column by column (rows can't be reassembled), and the compact layout's short dashed borders make Tesseract drop the seller/buyer lines. Fix the input before building the cascade.

- [x] Row-order metric in `eval/ocr_recall.py` (does each line item's description, quantity and amount land on one OCR line?) and a comparison of Tesseract page-segmentation modes
- [x] Remove dashed and dotted borders too (join short gaps before line detection): tried and **not adopted**. Joining gaps leaves thin slivers along text edges that get erased (OCR recall fell below 25%), and judging thickness on the joined shape fails because crossing grid lines form one thick component. Page segmentation mode 4 already recovered the compact layout's party lines, the main reason for this item.
- [x] Re-run `cheap-only`; update `docs/results.md`; record the choice

**Done when:** line-item count accuracy and the compact layout's party fields improve on `synthetic-v1`, with no regression on the held-out or Kaggle sets.

### W2D9: Confidence scoring

- [x] Confidence weights in config (initial 0.5 / 0.3 / 0.2)
- [x] `validator_signal` from validators implicating each field
- [x] `ocr_agreement`: normalized value found in OCR text or per-field regex match
- [x] `model_signal`: logprobs if the provider returns them, else agreement across 2 cheap runs, else 0.5 (decision record either way)
- [x] Write `confidence` and `validator_passed` on every `field_value`

**Done when:** every `field_value` carries a confidence.

### W2D10: Cascade router v1

- [x] Select fields to escalate: below `ESCALATION_THRESHOLD` or implicated in a failed validator (plus cross-check set for cross-field failures)
- [x] Call strong tier for only those fields; re-validate the merged result
- [x] Write `final_fields` with `accepted_from_tier`; mark remaining low-confidence fields `needs_review`
- [x] Document status → `done` or `needs_review`
- [x] Idempotency test for the strong step (kill/retry)

**Done when:** one document can finish with fields from two tiers.

### W2D11: Cascade configs

- [x] Threshold read from config in both worker and eval runner
- [x] `cascade-0.6/0.7/0.8/0.9.yaml`
- [x] Eval metrics: escalation rate and human review rate
- [x] Run all four

**Done when:** four cascade runs exist.

### W2D12: Cost accounting check

- [x] Per-run and per-document cost totals from `prices.yaml`
- [ ] Compare against the provider usage dashboard for a known window; fix any token-counting gaps (cached tokens, retries, failed calls)
- [x] Note the comparison in a decision record

**Done when:** totals match the provider usage dashboard within a few percent.

### W2D13: Bigger dataset

- [x] Generator noise: skew, blur, stamps, low resolution (seeded)
- [x] Find permissively licensed public sample invoices (~20); hand-label them in a separate folder. If none found, label heavier-noise synthetic docs and record that.
- [x] Dataset of ~60 documents; report synthetic and public accuracy separately
- [x] Rerun all six configs (superseded after decision 012: cheap-only, cascade-0.7 and strong-only on every set, cascade-0.8 on both noisy sets; cascade-0.9 escalates nearly every field with one cheap sample, and the old 0.6 runs are listed in W2D13 above)

**Done when:** all configs have results on the larger set.

### W2D14: First results 🚦 Gate 1

- [x] Cost versus accuracy plot across all configs (saved under `docs/`)
- [x] Identify the knee of the curve
- [x] Draft `docs/results.md` with a one-paragraph verdict
- [x] 🚦 Report to the user: does the cascade save meaningful cost at near-equal accuracy? If not, stop and re-plan weeks 3 to 5 toward explaining why.

**Done when:** plot and verdict are committed and the user has seen them.

---

## Week 3: correction loop (backend)

### W3D15: Corrections schema and API

- [x] Migration: `corrections`
- [x] `POST /documents/{id}/corrections`: validate field name and value, write `correction`, update `final_fields` (source `human`), all in one transaction
- [x] API tests including invalid field names and repeated edits

### W3D16: Corrections become eval cases

- [x] Each correction creates or updates an `eval_case` (origin `correction`)
- [x] Accepting a field unchanged also records an eval case (value confirmed)
- [x] Document status → `done` once no field `needs_review`

### W3D17: Eval runs and results endpoints

- [x] `GET /eval/runs` and `GET /eval/runs/{id}` (per-field results, cost, rates)
- [x] Response schemas in `packages/schemas`

### W3D18: Eval on demand

- [x] Trigger an eval run from an endpoint or CLI (queued job, not inline in the request)
- [x] Runner includes correction-origin cases; report seed vs correction cases separately

### W3D19: Calibration table

- [x] Bucket field confidences (0.5–0.6 … 0.9–1.0) and compute actual accuracy per bucket
- [x] Store or compute per run; expose via the run detail endpoint
- [x] Add the table to `docs/results.md`

### W3D20: Calibration findings

- [x] If buckets are off (e.g. 0.9 is not ~90% correct), adjust weights toward validators in config and rerun (checked offline: it makes bad scans worse; weights kept, decision 012)
- [x] Gate 1 confidence fixes (decision 010): a null in a field every invoice carries fails its check; Tesseract word confidence as an OCR-quality signal; one cheap sample unless the second earns its cost. Measure on `synthetic-v1` plus fresh noisy held-out sets (new seeds), never on `synthetic-scan`/`synthetic-heavy`
- [x] Decision record with before/after calibration

### W3D21: Generate TS types and week wrap-up

- [x] Generate TS types from Pydantic schemas into `apps/web` (script + CI check that they are current)
- [x] End-to-end test: correction via API → eval case → appears in next eval run
- [x] 🚦 Re-run Gate 1 with the fixed confidence (cheap-only, strong-only, cascade at the knee, every dataset) and update the verdict in `docs/results.md` (decision 010)

**Week 3 done when:** a correction made through the API shows up as an eval case and appears in the next eval run.

---

## Week 4: review UI

Prerequisite: the user has added `DESIGN.md` at the repo root. Follow it for all UI. Use the Vercel skills.

### W4D22: Frontend foundation

- [x] TanStack Query setup, typed API client using generated types
- [x] App shell and routing (queue, document viewer, eval runs)
- [x] Design tokens from `DESIGN.md`

### W4D23: Upload and queue page

- [x] Drag-and-drop upload calling `POST /documents`
- [x] Document list with status and counts, polling while jobs run
- [x] Sort so `needs_review` and lowest-confidence documents come first

### W4D24: Document viewer

- [x] Page image display (server-rendered PNGs) with zoom
- [x] Bounding-box overlay scaled to the image

### W4D25: Field panel

- [x] List of final fields with value, confidence and source tier
- [x] Hover/select a field highlights its box on the page (and vice versa)

### W4D26: Edit and accept

- [x] Inline edit and accept actions calling the corrections endpoint
- [x] Optimistic update with rollback on error; keyboard shortcuts for next field / accept

### W4D27: Review flow

- [x] "Next document needing review" navigation
- [x] Empty, loading and error states

### W4D28: UI tests and review

- [x] Vitest component tests for the field panel and edit flow
- [x] Run Vercel `web-design-guidelines` review; fix findings
- [x] Browser check: fix a field, then confirm it appears in the next eval run

**Week 4 done when:** a reviewer can fix a field in the browser and the correction is saved and used by the eval.

---

## Week 5: Kubernetes 🚦 Gate 2

### W5D29: Dockerfiles

- [x] Production Dockerfiles for `web` (static build behind nginx), `api`, `worker` in `deploy/docker/`
- [x] Small images, non-root users, compose switched to use them

### W5D30: Kustomize base

- [x] Deployments for `web`, `api`, `worker` with resource requests/limits and readiness/liveness probes (`/healthz`, `/readyz`; worker probe defined)
- [x] In-cluster Postgres and Redis, Services, ConfigMap, Secrets (templated, no real values)
- [x] Migration Job

### W5D31: Local overlay and kind

- [x] `overlays/local` with MinIO (RustFS, decision 001); `make kind-up` creates the cluster, loads images, applies the overlay
- [x] Smoke test: upload one document through the cluster

### W5D32: KEDA

- [x] Install KEDA in kind
- [x] Verify the RQ queue key is a Redis list KEDA's Redis scaler can read (PLAN.md section 2 note); decision record
- [x] `ScaledObject` on the worker: min 1, max 5

### W5D33: Worker kill safety

- [x] Graceful shutdown handling; RQ failed/abandoned job requeue behavior verified
- [x] Test that a pod killed mid-job leads to exactly one finished attempt per `(document_id, tier)`

### W5D34: `make demo-k8s`

- [x] Script: upload 50 synthetic docs, watch workers scale up, kill one worker pod mid-job, wait for completion
- [x] Assertions: every document finishes, no duplicate attempts (query the unique key)

### W5D35: Cloud overlay and gate

- [x] `overlays/cloud` for k3s (S3-compatible bucket, ingress)
- [x] 🚦 Run the demo on kind and report results to the user. Do not start W6 until it passes.

**Week 5 done when:** the scripted demo passes on kind.

---

## Week 6: dashboard

### W6D36: Dashboard data endpoints

- [ ] Aggregations: per-field accuracy by config, cost per doc, escalation and review rates, calibration buckets

### W6D37: Dashboard layout

- [ ] Dashboard route and layout per `DESIGN.md`; run picker

### W6D38: Per-field accuracy view

- [ ] Per-field accuracy by config (table + chart); synthetic vs public split

### W6D39: Cost versus accuracy chart

- [ ] Interactive cost vs accuracy curve across configs, knee highlighted

### W6D40: Calibration chart

- [ ] Predicted confidence vs actual accuracy per bucket, with the ideal diagonal

### W6D41: Rates

- [ ] Escalation rate and human review rate per config

### W6D42: Wrap-up

- [ ] Component tests; check every number against `eval_runs` directly

**Week 6 done when:** the dashboard shows real numbers from `eval_runs`.

---

## Week 7: hardening

### W7D43: Failure states in the pipeline

- [ ] Every step sets `failed` with a reason on unrecoverable errors (bad PDF, OCR failure, model error)
- [ ] Retry policy with backoff for transient errors

### W7D44: Safe retry

- [ ] `POST /documents/{id}/retry` re-enqueues only unfinished steps; idempotency tests

### W7D45: Spend cap behavior

- [ ] When the cap is hit: jobs pause or fail clearly (not silently), status visible in API
- [ ] Test the cap end to end with a low limit

### W7D46: Failure paths in the UI

- [ ] Failed documents show the reason and a retry button; spend-cap banner

### W7D47: Input edge cases

- [ ] Oversized files, non-PDF images, multi-page invoices, empty pages; tests for each

### W7D48: Observability basics

- [ ] Structured logs with `document_id` and `tier` on every line; request ids in the API

### W7D49: Stretch or buffer

- [ ] Only if Gates 1 and 2 passed: second document type (bank statements). Otherwise use as buffer for earlier slippage.

**Week 7 done when:** a failed job shows a clear state and can be retried safely.

---

## Week 8: ship

### W8D50: Cloud VM

- [ ] Provision a small VM, install k3s, set up the S3-compatible bucket
- [ ] Spend cap on the model provider account itself (not only in code)

### W8D51: Cloud deploy

- [ ] Apply `overlays/cloud`, TLS on ingress, seed demo data, confirm the live link works

### W8D52: Demo page

- [ ] Public demo page using the taste skill (`design-taste-frontend`)

### W8D53: README

- [ ] Headline number in the first two lines; architecture diagram; cost vs accuracy plot
- [ ] Run locally in three commands; how to run and read the eval
- [ ] Calibration findings and limitations stated plainly

### W8D54: Decision records and results

- [ ] Review all `docs/decisions/` entries; finalize `docs/results.md`
- [ ] Scan the repo for real personal or financial data and secrets

### W8D55: Demo video and stories

- [ ] Demo video script and recording (upload, review, k8s kill demo, dashboard)
- [ ] Notes for the four interview stories, each with its measured number

### W8D56: Final check

- [ ] Walk through PLAN.md section 14 checklist; tick every box
- [ ] Resume bullet filled in with real X, Y, N from the eval

**Week 8 done when:** the live link works and the README matches PLAN.md section 14.

---

## Backlog (not scheduled)

- **Better OCR for bad scans (decide at the end of W4, with real invoices).** Runs 41–43 show bad scans are an OCR problem, not a model problem: Tesseract gets only 32–62% of true values into its text on `synthetic-heavy`, and no config passes 41% on `synthetic-heavy-heldout`. Two options, in this order:
  1. **Scan preprocessing** before Tesseract (deskew, denoise and stamp removal, sharpening, upscaling low-resolution pages), in the existing `preprocess.py`. Zero cost per document, and free to measure with `eval.ocr_recall` (no model calls). Tune on a new noisy *tuning* set (new seed) and measure on the held-out sets only. Stays within "Tesseract first".
  2. **Image crops of flagged fields for the strong tier.** Escalation sends a crop of where each flagged value is printed, alongside the notes: the new evidence the first Gate 1 said escalation needs, which could make the cascade earn its cost. Image tokens are spent on escalated fields only. It reverses the earlier "better OCR, not images" choice and revisits PLAN.md section 15's OCR default, so it needs a decision record and an eval config of its own.

  The user will bring some real invoices at the end of W4 (gitignored `eval/datasets/private/`, never committed). Synthetic noise shows the bottleneck, but real scans and phone photos fail differently, so decide between these options on that data.
- **Vendor memory, then retrieval.** Recurring vendors are the only part of an invoice past documents can inform (name, GSTIN, invoice-number pattern), so: (1) a vendor profile keyed on the checksum-valid seller GSTIN, built from reviewed values (corrections and acceptances), used to fill or check vendor fields; (2) only if the GSTIN is unreadable, similarity search over OCR text with pgvector in the existing Postgres. Guards: any value from memory must still appear in the current OCR text or go to review (a copied GSTIN passes every validator); in evals, retrieve only from documents uploaded earlier, never the scored one. Needs a dataset with recurring vendors and a time split, and is measured as its own eval config (seller-field errors on repeat vendors vs extra cost). Candidate for the W7 stretch slot or after W8.
