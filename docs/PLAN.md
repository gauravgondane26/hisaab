# Hisaab: Build Plan

Single source of truth for building this project. Read the whole file before writing any code.

## 0. How to use this file (instructions for Claude Code)

- Work through section 12 (Build order) in order, one task at a time. Do not skip ahead.
- Each task has a "Done when" line. A task is finished only when that line is true and tests pass.
- Work on each task on its own branch (for example `w1d3-validators`), with at most one commit per sub-task from `roadmap.md` (fewer when sub-tasks are small), each message naming the task ID (for example `W1D3: GSTIN checksum validator`). Merge to `main` only after the user reviews.
- Everything in section 2 is already decided. Do not reopen those decisions or ask about them.
- Anything in section 15 has a default. Use the default and record the choice in `docs/decisions/`. Only stop and ask the user at the gates in section 13.
- Keep generated code minimal. Do not add libraries, abstractions or features that the current task does not need.
- Update this file's checkboxes in section 12 as tasks complete.

## 1. What we are building

A full-stack AI application that extracts structured data from Indian GST invoices, and proves that a **validator-gated model cascade** cuts cost per document at near-equal field accuracy.

The cascade: a cheap model extracts first, deterministic validators check every field, only fields that fail validation or score low on confidence escalate to a stronger model, and only fields still uncertain after that go to a human reviewer. Human corrections become labeled eval cases. An eval harness replays a labeled dataset under different configs and reports per-field accuracy and cost.

Resume headline to earn (numbers come from the eval, never guessed):
"Cut per-document extraction cost by X% at Y% field accuracy using a validator-gated model cascade, evaluated on N labeled documents."

This is a statement project for a full-stack engineer role in India. It must show: real AI engineering (evals, calibration, cost control), solid backend (queues, idempotency, Postgres), a polished frontend (review UI), and Kubernetes.

Out of scope: training or hosting models, auth beyond one demo user, billing, multi-tenancy, handwritten or non-English invoices, real personal or financial documents.

## 2. Locked decisions

| Decision | Choice |
| --- | --- |
| Backend language | Python 3.12 |
| API framework | FastAPI, Pydantic v2 |
| Frontend | React, TypeScript, Vite |
| Database | Postgres 16 with Alembic migrations (SQLAlchemy 2.x) |
| Queue | Redis with RQ (queues are Redis lists, which KEDA's Redis scaler can read; verify in W5) |
| Object storage | MinIO locally, S3-compatible bucket in the cloud |
| OCR (cheap tier input) | Tesseract first, behind an interface so it can be swapped |
| Deployment | Docker, docker-compose for dev, kind for local Kubernetes, Kustomize overlays, KEDA for worker autoscaling, k3s on a small VM for the live demo |
| Money type | `Decimal` everywhere. Never float. |
| Test runner | pytest for Python, Vitest for the frontend |
| Package management | `uv` for Python, `pnpm` for the frontend |

## 3. Working rules

1. **Test-first for validators.** Write failing tests, then the code.
2. **No real data.** Only synthetic invoices (generated here) and public samples with clear licenses. Never commit real invoices or bank statements.
3. **No secrets in the repo.** Provide `.env.example`. Real keys live in `.env` (gitignored) and Kubernetes Secrets.
4. **Spend cap.** The LLM client must enforce `MAX_DAILY_SPEND_USD` and refuse calls once it is hit. Build this in W1D6 before the first real model call.
5. **Idempotent jobs.** A queue job is keyed on `(document_id, tier)`. Retrying a job must never create a second attempt row for the same step.
6. **Record provenance.** Every attempt stores model name, prompt version, cost, latency and raw output.
7. **Provider-agnostic LLM client.** One `LLMClient` interface, provider and model names come from config. Do not hardcode model names or prices in code.
8. **Prices are config.** `config/prices.yaml` holds input and output price per million tokens for each model. The user fills it in on the day from the provider's current price list. Do not guess prices.
9. **Decisions are written down.** Short notes in `docs/decisions/NNN-title.md` (context, choice, why).
10. **Evidence before polish.** Do not spend time on UI styling until the cascade eval (W2D14) has produced numbers.

## 4. Dev tooling (set up on Day 1)

Ask the user before installing anything marked "ask first".

| Tool | Purpose | Setup |
| --- | --- | --- |
| Ponytail (https://github.com/DietrichGebert/ponytail) | Keeps generated code minimal | Install as a Claude Code plugin per its README |
| Vercel agent skills (https://github.com/vercel-labs/agent-skills) | React performance, composition, UI review. Use `react-best-practices`, `composition-patterns`, `web-design-guidelines`. Ignore `deploy-to-vercel`. | `npx skills add vercel-labs/agent-skills` |
| Taste skill (https://github.com/Leonxlnx/taste-skill) | Design quality for the public demo page and README visuals only. Needs Node 22+ and local Chrome. | `npx skills add https://github.com/Leonxlnx/taste-skill --skill "design-taste-frontend"` when building the demo page (W8) |
| awesome-design-md (https://github.com/VoltAgent/awesome-design-md) | A DESIGN.md that keeps the review UI and dashboard visually consistent | The user picks one dense, tool-like DESIGN.md and copies it to the repo root before W4. Follow it for all UI. Do not copy brand logos or assets. |
| OmniRoute (https://github.com/cheaper-inference/OmniRoute) | A local gateway the user may use to lower token cost while coding | **Ask first.** It holds provider keys. It is a dev tool only and must never appear in the product code, the architecture or the README story. |

## 5. Repo layout

```text
hisaab/
  PLAN.md                  this file
  CLAUDE.md                short pointer: "follow PLAN.md, use DESIGN.md for UI"
  DESIGN.md                added before W4
  apps/
    web/                   React + TypeScript (Vite): upload, review UI, dashboard
    api/                   FastAPI: uploads, documents, corrections, eval endpoints
    worker/                RQ worker: OCR, extraction, validation, routing
  packages/
    schemas/               Pydantic models (source of truth); generate TS types from them
    validators/            Pure functions: GSTIN, totals, dates, tax consistency
  eval/
    datasets/              synthetic generator output + labeled public samples
    generator/             synthetic invoice generator
    runner/                replays a dataset under a config, writes eval runs
    configs/               cheap-only.yaml, strong-only.yaml, cascade-0.6/0.7/0.8/0.9.yaml
  config/
    prices.yaml            model prices (filled by the user)
  deploy/
    docker/                one Dockerfile per app
    k8s/                   base manifests, local and cloud overlays, KEDA ScaledObject
  docs/
    decisions/             short decision records
    results.md             eval numbers and plots
  docker-compose.yml
  Makefile
  .env.example
```

Environment variables (all in `.env.example`): `DATABASE_URL`, `REDIS_URL`, `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `LLM_PROVIDER`, `LLM_API_KEY`, `CHEAP_MODEL`, `STRONG_MODEL`, `ESCALATION_THRESHOLD` (default 0.8), `MAX_DAILY_SPEND_USD`.

Makefile targets to provide: `up`, `down`, `test`, `migrate`, `seed-data`, `eval CONFIG=<path>`, `kind-up`.

## 6. Domain spec

### Fields to extract

Scalar fields (these are what the eval scores):

- `invoice_number`, `invoice_date`
- `seller_name`, `seller_gstin`, `buyer_name`, `buyer_gstin`
- `taxable_total`, `cgst`, `sgst`, `igst`, `grand_total`

Line items (list): `description`, `hsn_sac`, `quantity`, `rate`, `taxable_value`. The eval scores line item count and the sum check, not every sub-field, to keep scoring simple.

### Normalization (before comparing to ground truth)

- Amounts: strip currency symbols and commas, parse to `Decimal`, quantize to 2 places.
- Dates: parse common Indian formats (DD/MM/YYYY, DD-MM-YYYY, DD Mon YYYY) to ISO `YYYY-MM-DD`.
- GSTIN: uppercase, strip spaces.
- Names: collapse whitespace, case-insensitive compare.

### Validators (pure functions in `packages/validators`)

Each returns a result with `passed`, `reason`, and the list of field names it implicates.

1. **GSTIN format and checksum.** 15 characters: 2-digit state code, 10-character PAN pattern, 1 entity digit, the letter `Z`, 1 checksum character. Checksum: map characters `0-9A-Z` to values 0 to 35. For the first 14 characters at 0-based index `i`, multiply the value by 1 if `i` is even and 2 if odd, then add `value // 36 + value % 36` to a running sum. The check character is the value `(36 - sum % 36) % 36`. Verify the implementation against at least three known-valid GSTINs in tests.
2. **Tax consistency.** If seller and buyer state codes (first two GSTIN digits) match, expect CGST and SGST equal and IGST zero. If they differ, expect IGST and no CGST or SGST.
3. **Totals.** Sum of line item taxable values equals `taxable_total`. `taxable_total + cgst + sgst + igst` equals `grand_total`. Allow a tolerance of 1.00 rupee for round-off.
4. **Dates.** Valid calendar date, not in the future.
5. **Required fields.** `invoice_number`, `invoice_date`, `seller_gstin`, `grand_total` must be present and non-empty.

Cross-field validators (totals, tax consistency) implicate several fields. When one fails, escalate all implicated fields.

## 7. Pipeline and cascade spec

Per document, in a worker:

1. **OCR.** Tesseract, producing text plus word-level bounding boxes. Store page images (rendered server-side) so the review UI can overlay boxes.
2. **Cheap tier.** Call the cheap model with the OCR text and a strict Pydantic schema. Store an `extraction_attempt` (tier `cheap`) and a `field_value` per field with its source bounding box (matched from OCR words).
3. **Validate and score.** Run all validators. Compute a confidence per field.
4. **Escalate.** For every field with confidence below `ESCALATION_THRESHOLD` or implicated in a failed validator, call the strong tier for only those fields (plus a cross-check field set where a cross-field validator failed). Store a second attempt (tier `strong`). Re-validate.
5. **Route.** Fields that pass go to `final_fields` with `accepted_from_tier`. Fields still below threshold after the strong tier are marked `needs_review`, and the document status becomes `needs_review`.
6. **Human review.** A person edits or accepts fields in the UI. Each edit writes a `correction`, updates `final_fields` (source `human`), and creates an `eval_case`.

### Confidence score (initial formula, tune with calibration)

```text
confidence = 0.5 * validator_signal + 0.3 * ocr_agreement + 0.2 * model_signal
```

- `validator_signal`: 1.0 if every validator touching the field passed, 0.0 if any failed.
- `ocr_agreement`: 1.0 if the extracted value (normalized) appears in the OCR text or matches a regex pass for that field, else 0.0.
- `model_signal`: use token logprobs if the provider returns them, otherwise agreement across 2 sampled runs for the cheap tier. If neither is available, use 0.5 and say so in the decision record.

The calibration check (section 10) tells us whether to change these weights. Weights live in config, not code.

### Idempotency and retries

- Job key is `(document_id, tier)`. Add a unique constraint on `extraction_attempts(document_id, tier)`.
- Workers must be safe to kill mid-job. A retried job either finds the finished attempt and skips, or redoes the unfinished step. Never produce duplicates.
- Eval runs call the pipeline functions in memory and write only to `eval_*` tables. They must not write to `extraction_attempts` or `final_fields`.

## 8. Data model (Postgres)

| Table | Key columns |
| --- | --- |
| `documents` | id, storage_key, doc_type, status (`uploaded`, `ocr_done`, `extracted`, `needs_review`, `done`, `failed`), created_at |
| `extraction_attempts` | id, document_id, tier (`cheap`, `strong`), model, prompt_version, cost_usd, latency_ms, raw_output (jsonb), created_at. Unique on (document_id, tier) |
| `field_values` | id, attempt_id, field_name, value, confidence, validator_passed, bbox (jsonb) |
| `final_fields` | id, document_id, field_name, value, accepted_from_tier (`cheap`, `strong`, `human`), needs_review |
| `corrections` | id, document_id, field_name, old_value, new_value, created_at |
| `eval_cases` | id, document_id, field_name, expected_value, origin (`seed`, `correction`) |
| `eval_runs` | id, config_name, git_sha, total_cost_usd, created_at |
| `eval_results` | id, run_id, document_id, field_name, predicted, correct, tier_used, cost_usd |

## 9. API surface (minimum)

- `POST /documents` upload a file, store it, create the row, enqueue the job. Returns the document id.
- `GET /documents` list with status and counts.
- `GET /documents/{id}` document, final fields, page image URLs, bounding boxes.
- `POST /documents/{id}/corrections` save a human edit, create the eval case.
- `GET /eval/runs` list runs. `GET /eval/runs/{id}` per-field results.
- `GET /healthz` and `GET /readyz` for Kubernetes probes.

## 10. Eval harness spec

Command: `make eval CONFIG=eval/configs/<name>.yaml`. It loads all `eval_cases`, runs the pipeline in memory under that config, and writes one `eval_runs` row plus `eval_results`.

Configs: `cheap-only`, `strong-only`, `cascade-0.6`, `cascade-0.7`, `cascade-0.8`, `cascade-0.9`.

Metrics (per field and overall):

- Exact-match accuracy after normalization.
- Document-level accuracy (every scalar field correct).
- Cost per document, escalation rate (share of fields sent to the strong tier), human review rate.

Outputs:

- A cost versus accuracy plot across all configs. Pick the knee of the curve.
- A calibration table: bucket fields by confidence (for example 0.5 to 0.6, ..., 0.9 to 1.0) and show actual accuracy per bucket. If 0.9 confidence is not roughly 90% correct, document it and shift weight toward validators.
- Write the headline numbers into `docs/results.md`.

### Dataset

- **Synthetic generator** (`eval/generator`): Python with Faker (`en_IN`), renders PDFs from HTML templates (for example WeasyPrint). Seeded randomness so the same seed produces the same files. Generates valid GSTINs using the checksum from section 6. Starts with 3 layouts, later adds noise (skew, blur, stamps, low resolution). Writes a ground-truth JSON beside each PDF.
- **Public samples:** about 20 hand-labeled public invoices, kept in a separate folder. Report accuracy on this set separately, because synthetic data flatters models.

## 11. Kubernetes spec

- Separate deployments: `web`, `api`, `worker`. Each has resource requests and limits plus readiness and liveness probes.
- KEDA `ScaledObject` on the worker deployment, scaling on the Redis queue length. Minimum 1 replica, a sensible maximum (default 5) so a bad day cannot run up the API bill.
- Postgres and Redis run in-cluster for the demo. Object storage via MinIO locally and a cheap bucket in the cloud.
- Kustomize `base` plus `overlays/local` (kind) and `overlays/cloud` (k3s). Secrets for API keys.
- **Demo to script** (`make demo-k8s`): upload 50 synthetic documents, show workers scaling up, kill one worker pod mid-job, confirm every document finishes exactly once.

## 12. Build order

Mark each box when done. "Done when" is the acceptance test.

### Week 1: foundation and a cheap-only baseline

- [x] **W1D1** Monorepo skeleton, docker-compose with Postgres, Redis and MinIO, FastAPI health endpoint, Makefile, `.env.example`, CI running lint and tests, tooling from section 4. Done when: `make up` starts everything and CI is green.
- [x] **W1D2** Synthetic invoice generator v1: 3 layouts, valid GSTINs, seeded, ground-truth JSON. Done when: 20 labeled PDFs regenerate identically from a seed.
- [x] **W1D3** Validators package, test-first (section 6). Done when: 30 or more unit tests pass, including known-valid and known-invalid GSTINs.
- [x] **W1D4** Alembic migrations for `documents`, `extraction_attempts`, `field_values`, `final_fields`. Upload endpoint writing to object storage. Done when: a curl upload creates a stored file and a document row.
- [x] **W1D5** RQ queue and worker skeleton with idempotent jobs, Tesseract OCR step, page image rendering. Done when: an uploaded document reaches `ocr_done`, and a retried job writes no duplicate.
- [x] **W1D6** `LLMClient` with spend cap and price table, then cheap-tier extraction with a strict Pydantic schema. Cost and latency recorded on every attempt. Done when: all 20 documents process end to end with a cost on every attempt.
- [x] **W1D7** First eval run for `cheap-only`, written to `eval_runs`. Numbers committed to `docs/results.md`. Done when: a per-field baseline table exists in the repo.

### Week 2: strong tier and the cascade

- [x] **W2D8** Strong-tier extraction behind the same interface. Run `strong-only`. Done when: both baselines are stored in `eval_runs`.
- [x] **W2D9** Confidence scoring per field (section 7). Done when: every `field_value` carries a confidence.
- [x] **W2D10** Cascade router v1 (section 7). Done when: one document can finish with fields from two tiers.
- [x] **W2D11** Threshold in config and the four cascade configs. Done when: four cascade runs exist.
- [ ] **W2D12** Cost accounting from `prices.yaml`. Done when: totals match the provider usage dashboard within a few percent.
- [x] **W2D13** Grow the dataset to about 60 documents, including public samples and noisier synthetic ones. Rerun all configs. Done when: all configs have results on the larger set.
- [x] **W2D14** First cost versus accuracy plot and a draft of `docs/results.md` with a one-paragraph verdict. **Gate 1, see section 13.**

### Weeks 3 to 8

| Week | Work | Done when |
| --- | --- | --- |
| 3 | Correction loop (backend): corrections API, corrections become eval cases, eval reruns on demand, calibration table reported | A correction made through the API shows up as an eval case and appears in the next eval run |
| 4 | Review UI: upload and queue page, document viewer with page image and bounding-box highlighting, edit and accept fields, low-confidence documents first. Follow `DESIGN.md`. Use the Vercel skills. | A reviewer can fix a field in the browser and the correction is saved and used by the eval |
| 5 | Kubernetes: Dockerfiles, Kustomize base and overlays, probes, resource limits, KEDA scaler, `make demo-k8s`. **Gate 2, see section 13.** | The scripted demo passes on kind |
| 6 | Dashboard: per-field accuracy by config, cost versus accuracy curve, calibration chart, escalation and review rates | Dashboard shows real numbers from `eval_runs` |
| 7 | Hardening: error and retry states, spend-cap behavior, failure paths in the UI. Stretch: a second document type (bank statements) only if Gates 1 and 2 passed. | A failed job shows a clear state and can be retried safely |
| 8 | Ship: cloud deploy on k3s with a spend cap on the model account, README with numbers and the plot, demo video script, decision records, resume bullet | Live link works and README matches section 14 |

## 13. Checkpoints and gates

**Gate 1 (W2D14): does the thesis hold?** Compare `cheap-only`, `strong-only` and the cascade configs. Write the verdict in `docs/results.md`.

- If the cascade saves meaningful cost at near-equal accuracy, continue as planned.
- If it does not, stop and tell the user. Do not force a savings number. Weeks 3 to 5 then shift toward explaining why (which fields break the cascade, whether confidence is miscalibrated) and the write-up reports that honestly.

**Gate 2 (W5): the Kubernetes demo.** 50 documents, workers scale up under KEDA, one worker killed mid-job, every document finishes exactly once. Do not start W6 until this passes. If time runs short, cut the second document type and dashboard polish before cutting this demo.

## 14. Definition of done and README checklist

- [ ] Headline number (cost saving at accuracy) in the first two lines of the README
- [ ] Architecture diagram and the cost versus accuracy plot
- [ ] Run locally in three commands
- [ ] How to run the eval and read its output
- [ ] Calibration findings, stated plainly
- [ ] Limitations and next steps, stated plainly
- [ ] Demo video and live link
- [ ] Decision records in `docs/decisions/`
- [ ] No real personal or financial data anywhere in the repo

Four interview stories this project should produce, each with a measured number: cheaper at equal accuracy, when model confidence lied, safe retries (kill a worker mid-job), and what a human must review.

## 15. Defaults for open decisions

Use these. Record each in `docs/decisions/`. Change only if the default proves unworkable.

| Question | Default |
| --- | --- |
| Which models are cheap and strong | Pick one low-cost and one higher-capability model from the configured provider's current list. Names live in `.env`, prices in `config/prices.yaml` (user fills in). |
| LLM provider | Whatever the user puts in `LLM_PROVIDER` and `LLM_API_KEY`. Code stays provider-agnostic. |
| OCR | Tesseract. Revisit only if baseline OCR accuracy on the public samples is clearly the bottleneck. |
| PDF to image | Render pages server-side to PNG so the UI overlays boxes on images, not a PDF viewer. |
| Queue library | RQ. |
| Public sample invoices | Look for permissively licensed sample invoices. If none are found, label more synthetic documents with heavier noise and say so in the README. |
| Frontend state and data | TanStack Query for server state, plain React state otherwise. Add nothing heavier. |

## 16. First message to paste into Claude Code

> Read PLAN.md fully. Do W1D1 only: set up the monorepo, docker-compose, FastAPI health endpoint, Makefile, `.env.example` and CI, then follow section 4 to set up the dev tooling (ask me before installing OmniRoute). Commit when "Done when" is true, tick the box in PLAN.md, and stop so I can review before W1D2.
