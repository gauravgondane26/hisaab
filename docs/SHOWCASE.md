## The problem

Indian businesses process millions of GST invoices. Sending every invoice to a frontier LLM works, but it's expensive. Sending everything to a cheap model is cheap, but the errors are silent. Hisaab answers a narrower question with numbers: **which fields actually need the expensive model, and which need a human?**

## How it works

```mermaid
flowchart LR
    U[Upload PDF] --> API[FastAPI]
    API --> S3[(Object storage)]
    API --> Q[[Redis / RQ queue]]
    Q --> W[Worker]
    W --> OCR[Tesseract OCR<br/>+ table-line removal]
    OCR --> C[Cheap LLM<br/>extracts all fields]
    C --> V{Validators +<br/>per-field confidence}
    V -- pass --> F[(final_fields)]
    V -- fail / low confidence --> S[Strong LLM<br/>only flagged fields,<br/>told why they failed]
    S --> V2{Re-validate}
    V2 -- pass --> F
    V2 -- still uncertain --> R[Human review UI]
    R --> F
    R --> E[(eval_cases)]
    E --> H[Eval harness<br/>replays configs]
    H --> D[Dashboard:<br/>cost vs accuracy,<br/>calibration]
```

1. **OCR.** Tesseract with word boxes. Table borders are stripped before OCR, which alone moved cheap-tier accuracy from 82.7% to 92.7% (**measured**).
2. **Cheap tier.** A low-cost model extracts 11 scalar fields plus line items into a strict Pydantic schema.
3. **Deterministic validators.** GSTIN checksum (mod-36), CGST/SGST vs IGST by state code, line-item and grand totals within ₹1, date sanity, required fields.
4. **Confidence per field.** Validator signal + OCR agreement + model self-agreement, with weights kept in config and checked against a calibration table.
5. **Escalation.** Only failing or low-confidence fields go to the strong model, along with the reason they were flagged ("checksum fails", "unknown state code 'LY'").
6. **Human review.** Anything still uncertain goes to a reviewer. Every correction becomes a labeled eval case, so the eval set grows with use.

## What's in the finished project

| Area                    | What it does                                                                                                                                                                                                                                                                                      |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Extraction pipeline** | OCR → cheap tier → validators → targeted escalation → routing. Idempotent jobs keyed on `(document_id, tier)`, safe to kill mid-job                                                                                                                                                               |
| **Eval harness**        | Replays labeled datasets in memory under `cheap-only`, `strong-only` and `cascade-0.6…0.9`. Reports per-field accuracy, cost, escalation rate, review rate, "wrong and not flagged" and a calibration table. Runs from the CLI or on demand through the API, with a budget check before every run |
| **Cost control**        | Provider-agnostic `LLMClient` (OpenAI and Anthropic adapters). Prices only from `config/prices.yaml`, a hard daily spend cap in Redis, per-model usage ledger reconciled against the provider dashboard                                                                                           |
| **Review UI**           | React + TypeScript. Queue sorted lowest confidence first, page image with bounding-box highlights, edit or accept each field                                                                                                                                                                      |
| **Dashboard**           | Per-field accuracy by config, cost-vs-accuracy curve, calibration chart, escalation and review rates, all from live `eval_runs`                                                                                                                                                                   |
| **Kubernetes**          | Kustomize base + kind/k3s overlays, probes, resource limits, KEDA scaling workers on queue length. Demo: 50 documents, workers scale up, one pod killed mid-job, every document finishes exactly once                                                                                             |
| **Live demo**           | k3s on a small VM, spend-capped model account                                                                                                                                                                                                                                                     |

## Retrieval: vendor memory and RAG

Most of an invoice is new each time, but the **vendor** repeats. A business gets invoices from the same suppliers every month, so earlier documents can inform the seller fields (name, GSTIN, invoice-number pattern) and nothing else. The retrieval plan is built around that and goes in two steps, cheapest first:

```mermaid
flowchart LR
    X[New invoice<br/>after OCR + cheap tier] --> G{Seller GSTIN<br/>checksum-valid?}
    G -- yes --> P[(Vendor profile<br/>keyed on GSTIN,<br/>built from reviewed values)]
    G -- no / unreadable --> K[pgvector similarity search<br/>over OCR text of<br/>earlier documents]
    K --> P
    P --> C{Remembered value<br/>appears in this<br/>invoice's OCR text?}
    C -- yes --> F[Fill / check<br/>vendor fields]
    C -- no --> R[Human review]
```

1. **Vendor profile (exact lookup).** A profile keyed on the seller GSTIN after it passes the checksum, built only from human-reviewed values (corrections and acceptances). It fills in or cross-checks vendor fields the cheap model missed or misread.
2. **Similarity search (RAG fallback).** Only when the GSTIN is unreadable: embed the OCR text and search earlier documents with **pgvector in the existing Postgres** (no new datastore) to find the vendor, then use its profile.

**Guards that keep retrieval honest:**

- **Memory never overrides evidence.** A value from memory must also appear in the current invoice's OCR text, or the field goes to review. A copied GSTIN passes every validator, so retrieval could otherwise introduce confident, silent errors, the same failure mode calibration already found.
- **No leakage in evals.** Retrieval only sees documents uploaded _before_ the one being scored, never the scored document itself.
- **Measured like everything else.** It gets its own eval config on a dataset with recurring vendors and a time split, and reports seller-field errors on repeat vendors against the extra cost. If it doesn't pay for itself, it doesn't ship.

Result: `{seller-field error rate on repeat vendors: before → after, extra cost per document}`

## Engineering highlights

- **Money is `Decimal` end to end.** Never float; amounts quantized to 2 places, ₹1 round-off tolerance.
- **Eval isolation.** Eval runs never write to production tables. Each run records git SHA, OCR engine fingerprint and trigger, so a result can't silently come from stale code.
- **Provenance.** Every model attempt stores model, prompt version, cost, latency and raw output.
- **Test-first validators.** GSTIN checksum verified against known-valid GSTINs. Integration tests run against real Postgres, Redis and S3-compatible storage in CI.
- **Seeded synthetic data.** A Faker (`en_IN`) + WeasyPrint generator produces byte-identical invoices from a seed, across 4 layouts, with scanner noise (skew, blur, JPEG, stamps). No real financial data anywhere in the repo.
- **11 decision records** in `docs/decisions/` covering storage, OCR, provider choice, confidence signals, cascade routing, cost accounting and the Gate 1 call.

## Findings worth talking about (measured)

These are real results, including the ones that didn't flatter the thesis.

| Finding                                                    | Evidence                                                                                                                                                              |
| ---------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Cheap + validators ≈ strong, at a fraction of the cost** | 99.1% vs 99.1% scalar accuracy, $0.00047 vs $0.0071 per document                                                                                                      |
| **The reason fixes errors, not the bigger model**          | Two OCR-garbled GSTINs: the strong model copied them wrong when asked plainly, and fixed both once told _why_ the checksum failed                                     |
| **Cascade stops silent errors**                            | Wrong-and-unflagged values: 3 → 0 on clean invoices, 9 → 1 on scanned ones                                                                                            |
| **Confidence lied in the middle of the scale**             | On bad scans, fields scored 0.7–0.8 were right only 16% of the time, worse than the 0.5–0.6 bucket. Cause: a missing value passes every validator ("confident nulls") |
| **Bad OCR defeats every model**                            | Heavy-noise scans: 53–56% accuracy whichever model reads them. The information is gone before the LLM sees it                                                         |

## Four interview stories

1. **Cheaper at equal accuracy.** Where the saving really came from (the cheap tier plus validators) and what the cascade adds on top: `{final numbers}`.
2. **When model confidence lied.** Calibration exposed that "every check passed" meant "nothing was there to check". How the routing rules changed and what the re-run showed: `{W3D20 result}`.
3. **Safe retries.** Killing a worker pod mid-job under KEDA autoscaling, with every document still finishing exactly once: `{W5 demo result}`.
4. **What a human must review.** The review rate per config, and how corrections feed back into the eval set: `{review rate}`.

## Tech stack

**Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Postgres 16, Redis + RQ, Tesseract
**AI:** provider-agnostic LLM client (OpenAI / Anthropic), strict structured output, confidence scoring, eval harness with calibration, retrieval with pgvector _(stretch)_
**Frontend:** React, TypeScript, Vite, TanStack Query, Vitest
**Infra:** Docker, docker-compose, Kubernetes (kind, k3s), Kustomize, KEDA, S3-compatible storage, GitHub Actions CI
**Tooling:** uv, pnpm, ruff, ESLint
