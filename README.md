# Hisaab

**A cheap model with validator-gated review reads Indian GST invoices as accurately as a strong model at 1/12 of the cost (99.1% field accuracy at $0.0006 vs $0.0071 per invoice), and sends 98–100% of its errors to a human.**
Measured on clean and office-scanned synthetic invoices, with every number from a recorded eval run; on badly scanned ones every configuration fails alike, because OCR is the limit.

<!-- Live demo and demo video: links added at launch (W8D51, W8D55). -->

Hisaab turns a GST invoice (PDF, scan or photo) into 12 structured fields: invoice number and date, seller and buyer names and GSTINs, taxable total, CGST, SGST, IGST, grand total and line items. A cheap model reads everything; deterministic tax-rule validators and a calibrated per-field confidence decide which fields a strong model should reread and which a person must check. Every correction a reviewer makes becomes a labeled test case for the next eval run.

## Results

Scalar field accuracy and cost per invoice, 20 synthetic invoices per dataset ([`docs/results.md`](docs/results.md), Gate 1 re-run):

| Dataset | Cheap model alone | Cascade (threshold 0.7) | Cascade: wrong, not flagged | Cascade: fields to review | Strong model alone |
| --- | --- | --- | --- | --- | --- |
| `synthetic-v1` (clean) | 99.1%, $0.00058 | **100%**, $0.00311 | 0 | 4.2% | 99.1%, $0.00710 |
| `synthetic-scan` (office scanner) | 99.1%, $0.00066 | 99.1%, $0.00408 | 1 | 9.2% | 99.1%, $0.00721 |
| `synthetic-scan-heldout` (never tuned on) | 93.6%, $0.00074 | 95.5%, $0.00666 | 2 | 15.4% | 93.6%, $0.00749 |
| `synthetic-heavy` (poor scan) | 57.7%, $0.00101 | 57.3%, $0.00957 | 17 | 50.8% | 53.2%, $0.00826 |
| `synthetic-heavy-heldout` (never tuned on) | 40.5%, $0.00099 | 36.8%, $0.01013 | 19 | 63.8% | 40.0%, $0.00762 |

![Cost per invoice against scalar field accuracy, one panel per dataset](docs/cost-vs-accuracy.svg)

What the numbers say:

- **The saving comes from the cheap model.** It matches or beats the strong model on every dataset at 8–13% of the cost.
- **The cascade's value is the gate, not the saving.** It costs 5–10× the cheap model alone and adds at most 2 points of accuracy, but it decides what a person must look at: 4% of fields on clean invoices, 9–15% on scans, with 0–2 errors slipping through. The project set out to show the cascade saves cost at near-equal accuracy; that thesis was **not clearly passed**, and this headline replaced it ([decision 013](docs/decisions/013-gate1-rerun-headline.md)).
- **Telling the strong model why a field was flagged is what fixes errors.** Asked plainly, it copied two OCR-garbled GSTINs exactly as the cheap model had; told the checksum failed, it fixed both.
- **Bad scans are an OCR problem.** Tesseract keeps only 17–62% of the true values in its text on the poor-scan sets, so no model can recover them, and the strong model is the least accurate there.

## How it works

```mermaid
flowchart LR
    U[Upload<br/>PDF, PNG or JPEG] --> API[FastAPI]
    API --> S3[(S3 storage)]
    API --> Q[[Redis queue]]
    Q --> W[RQ worker]
    W --> OCR[Tesseract OCR<br/>table lines removed]
    OCR --> C[Cheap model<br/>reads all 12 fields]
    C --> V{Validators +<br/>confidence per field}
    V -- all trusted --> F[(Final fields)]
    V -- flagged --> S[Strong model<br/>flagged fields only,<br/>told why]
    S --> V2{Re-validate}
    V2 -- resolved --> F
    V2 -- still uncertain --> R[Review UI]
    R --> F
    R -- corrections --> E[(Eval cases)]
    E --> H[Eval harness<br/>replays configs]
    H --> D[Dashboard]
```

1. **OCR.** Pages render to PNG (pypdfium2) and Tesseract reads text with word boxes. Table borders are removed first, which alone took the cheap model from 82.7% to 92.7% field accuracy on the first baseline ([decision 005](docs/decisions/005-ocr-line-removal-and-gstin-repair.md)).
2. **Cheap model.** Extracts every field into a strict schema; GSTINs misread with look-alike characters (`O`/`0`, `I`/`1`) are repaired only when exactly one fix passes the checksum.
3. **Validators.** Deterministic and test-first: the GSTIN check character (mod 36) and state code, CGST = SGST for a sale within one state or IGST alone across states, line items and grand total within ₹1, a real date not in the future, required fields present.
4. **Confidence per field.** `0.5 × validator signal + 0.3 × OCR word confidence + 0.2 × model signal`, with the weights in [`config/confidence.yaml`](config/confidence.yaml).
5. **Escalation.** Only fields that fail a validator or score below the threshold go to the strong model, with what was read and why it was flagged.
6. **Review.** Fields still uncertain go to a reviewer, who sees the page with the field's box highlighted and can edit or accept it from the keyboard. Each correction becomes an eval case.

The worker runs on Kubernetes with KEDA adding workers as the queue grows. Jobs are keyed on (document, tier) with a unique constraint, and each step commits before the next, so a worker can be killed mid-job and the retry neither repeats a paid model call nor writes a duplicate.

## Calibration findings

Confidence is only useful if a high score means a right answer, so every eval run reports accuracy by confidence bucket. The first calibration table showed it lying:

- **Confident nulls.** On badly scanned invoices, fields scored 0.7–0.8 were right only 16% of the time, and 0 of 63 on a fresh held-out set: worse than the bucket below. A value OCR lost entirely comes back as null, and a null passes every validator that applies to it.
- **Circular OCR agreement.** When the model copies garbled OCR text, the value "matches" the OCR, so "found in the OCR text" said nothing about whether it was right.
- **A second cheap sample didn't earn its cost.** Two readings of the same text by the same model agree even when both are wrong.

The fixes ([decision 012](docs/decisions/012-calibration-fixes.md)): a null in a field every invoice carries now fails its check, the OCR signal is Tesseract's own word confidence, and the cheap model reads once. Fields scored 0.8 or higher are now right 219/219 times on clean invoices and, on held-out sets never used for tuning, 193/196 on ordinary scans and 66/74 on bad scans, while only 19 of 166 bad-scan fields below 0.8 are right. The trust line sits at about 0.8.

What confidence still can't catch: a consistent OCR misread of a name. On an invoice uploaded through the review UI, the cheap model read "Kale" as "Ks!=" at confidence 0.837; names have no validator, and only the reviewer's correction exposed it.

## Run it locally

You need Docker, `make` and [uv](https://docs.astral.sh/uv/), plus an OpenAI API key for model calls.

```sh
cp .env.example .env   # then set LLM_API_KEY
make up                # Postgres, Redis, S3 storage, API, worker and UI; the first build takes a few minutes
make migrate           # create the database tables
```

Open http://localhost:8080 and drop in a PDF from [`eval/datasets/synthetic-v1/`](eval/datasets/synthetic-v1/). The API's docs are at http://localhost:8000/docs.

- **Cost.** An invoice costs about $0.0006 with the cheap model. `MAX_DAILY_SPEND_USD` in `.env` ($1.00 in `.env.example`) is a hard daily cap: once reached, model calls stop until 00:00 UTC, documents fail with that reason, and a banner says so.
- **Models and prices.** Model names come from `.env` (`CHEAP_MODEL`, `STRONG_MODEL`) and prices only from [`config/prices.yaml`](config/prices.yaml); the client refuses a call whose price is missing. An Anthropic adapter is selected with `LLM_PROVIDER=anthropic`.
- **Tests.** `make test` runs pytest and Vitest (integration tests use the compose services and skip without them); `make lint` runs ruff and ESLint.
- **Frontend development.** `cd apps/web && pnpm install && pnpm dev` serves the UI with hot reload on http://localhost:5173 against the compose API.

## Run the eval and read it

```sh
make eval CONFIG=eval/configs/cheap-only.yaml                           # synthetic-v1, about $0.01
make eval CONFIG=eval/configs/cascade-0.7.yaml DATASET=synthetic-scan   # about $0.08
```

The eval replays a labeled dataset through the same pipeline functions the worker uses, in memory, and writes only to the `eval_*` tables. Before each run it checks the worst-case cost against what's left of today's cap. It prints a markdown report:

- **Header:** run id, config, dataset, git commit (`-dirty` if uncommitted changes were present) and the OCR engine's fingerprint, so a result can always be traced to the code that produced it.
- **Summary:** scalar field accuracy, document accuracy (all 11 scalar fields right), line items, and cost per invoice, split by tier.
- **Routing** (cascades only): fields and documents escalated, fields and documents sent to review, and **wrong and not flagged**, the errors that would reach the books unseen. This is the number to watch.
- **Per field:** accuracy, and for cascades how often each field escalated, went to review or slipped through.
- **Calibration:** accuracy per confidence bucket. In a well-calibrated run it rises with confidence.

Reprint any run with `docker compose run --rm eval python -m eval.runner report --run-id N`. The dashboard (http://localhost:8080/dashboard) compares the latest run of each config per dataset; `make plot` redraws the cost-vs-accuracy figure above.

| Dataset | Invoices | What it tests |
| --- | --- | --- |
| `synthetic-v1` | 20 | Clean renders of three layouts; the only set used for tuning |
| `synthetic-heldout` | 12 | Bordered layouts with table styles never tuned on |
| `synthetic-scan`, `synthetic-scan-heldout` | 20 each | Office-scanner noise: 150–200 dpi, slight skew, blur, stamps |
| `synthetic-heavy`, `synthetic-heavy-heldout` | 20 each | Poor scans: 100–130 dpi, up to 4° skew, heavy blur and compression |
| `corrections` | grows | Your reviewed uploads, scored against your corrections |
| `external/kaggle-invoices` | 8 | Third-party samples, used only to check OCR changes generalize |

Every invoice is generated from a seed (`make seed-data` reproduces them byte for byte); see [decision 009](docs/decisions/009-noisy-datasets.md) and [decision 023](docs/decisions/023-repo-data-and-secrets.md) for what data the repo may hold.

## Kubernetes

`deploy/` holds production Dockerfiles (non-root, multi-stage), a Kustomize base and overlays for a local [kind](https://kind.sigs.k8s.io/) cluster and a k3s VM, and a KEDA `ScaledObject` that scales workers on the Redis queue length.

```sh
make kind-up     # kind cluster with KEDA; UI on http://localhost:8090
make kind-smoke  # one invoice end to end (one cheap model call)
make demo-k8s    # 50 invoices, scale-out, one worker killed mid-job (about $0.25)
```

Measured on kind: 50 invoices, workers scaled 1 → 5, one pod killed with SIGKILL while its document was mid-escalation, and every invoice finished exactly once in 247 s, with no duplicate attempt or final field.

## Limitations

- **The cascade doesn't save money over the cheap model.** Its job is routing, and on bad scans it costs more than the strong model alone.
- **Synthetic data only.** 112 generated invoices, 20 in most sets, so one invoice moves document accuracy by 5 points. No real invoice has been measured yet.
- **Bad scans defeat every model** because the information is gone from the OCR text.
- **Costs are computed, not reconciled.** They come from the price table and match the app's own spend ledger, but haven't been checked against the provider's bill ([decision 008](docs/decisions/008-cost-accounting.md)).
- **One demo user and no authentication.** Uploads and eval runs are open to anyone who can reach the app; the daily spend cap bounds the cost.

**Next:** measure real invoices; preprocess scans before OCR (free to measure with `python -m eval.ocr_recall`, no model calls); remember each vendor's confirmed name and GSTIN and use retrieval to find them on later invoices, shipped only if a repeat-vendor eval shows fewer silent errors at no added risk.

## Repository

| Path | What |
| --- | --- |
| `apps/api` | FastAPI: uploads, documents, review endpoints, eval endpoints, spend; SQLAlchemy models and Alembic migrations |
| `apps/worker` | RQ worker: page rendering, OCR, extraction, confidence, cascade routing, LLM client |
| `apps/web` | React + TypeScript review UI and dashboard (Vite, TanStack Query); types generated from the API's OpenAPI |
| `packages/schemas` | Pydantic models, the source of truth for the API and the generated TypeScript types |
| `packages/validators` | Pure, test-first validators (GSTIN checksum and repair, tax, totals, dates) |
| `eval/` | Invoice generator, eval runner, configs, datasets, plot and calibration tools |
| `config/` | Model prices and confidence weights |
| `deploy/` | Dockerfiles, Kustomize base and overlays, kind scripts |
| `docs/` | [Build plan](docs/PLAN.md), [results](docs/results.md), [decision records](docs/decisions/README.md) |

**Stack:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Postgres 16, Redis + RQ, Tesseract, OpenAI or Anthropic models, React 19, TypeScript, Vite, TanStack Query, Docker, Kubernetes (kind, k3s), Kustomize, KEDA, GitHub Actions, uv, pnpm.
