# Results

Every number here comes from an `eval_runs` row; rerun with `make eval CONFIG=eval/configs/<name>.yaml` and print any run with `python -m eval.runner report --run-id N`. Accuracy is normalized exact match (PLAN.md section 6). Costs use `config/prices.yaml` (decision 004).

## Final results (W8D54, 2026-11-26)

**Headline** ([decision 013](decisions/013-gate1-rerun-headline.md)): a cheap model with validator-gated review matches a strong model at 1/12 of the cost, and routes 98–100% of its errors to a human on clean and ordinarily scanned invoices. The thesis PLAN.md set out to test, that the cascade saves meaningful cost at near-equal accuracy, was **not clearly passed** (Gate 1, twice): the saving is the cheap model's, and the cascade's value is deciding what a person must see.

| Claim | Measured | Section below |
| --- | --- | --- |
| The cheap model matches the strong one | 99.1% vs 99.1% scalar accuracy on clean invoices, at $0.00058 vs $0.00710 per document (runs 30, 12) | Gate 1 re-run |
| A person reviews little | 4% of fields on clean invoices, 9–15% on scans, with 0–2 wrong values unflagged (cascade-0.7, runs 35–37) | Gate 1 re-run |
| Confidence of 0.8 or more can be trusted | Right 219/219 times on clean invoices, 193/196 on ordinary scans, 66/74 on bad scans | Calibration; [decision 012](decisions/012-calibration-fixes.md) |
| Bad scans are an OCR limit | No config passes 61% on `synthetic-heavy` or 41% on `synthetic-heavy-heldout`; OCR keeps only 17–62% of true values there | Gate 1 re-run; stale cascades re-run |
| A worker can die mid-job | 50 documents, workers 1 → 5, one pod killed with SIGKILL, every document finished exactly once in 247 s ($0.25) | Kubernetes demo |

**What these numbers don't establish:**

- **The bill.** Costs come from `config/prices.yaml` and match the app's own spend ledger, but haven't been compared with OpenAI's usage dashboard (W2D12, [decision 008](decisions/008-cost-accounting.md)).
- **Real invoices.** Every scored invoice is synthetic: 112 across six sets, 20 per set except 12 in `synthetic-heldout`. The 8 third-party samples are used for OCR checks only, and no real invoice has been measured.
- **Small sets.** One invoice is 5 points of document accuracy on a 20-invoice set.

## Runs 1–23: the first baselines and cascades

Later runs are in their own sections: 24–29 in [decision 012](decisions/012-calibration-fixes.md), 30–43 in the Gate 1 re-run, 44 under "Browser correction to eval", 45–49 under "Stale cascades re-run".

| Run | Config                                 | OCR                                  | GSTIN repair | Dataset                                | Scalar accuracy | Document accuracy | Cost / doc |
| --- | -------------------------------------- | ------------------------------------ | ------------ | -------------------------------------- | --------------- | ----------------- | ---------- |
| 1   | `cheap-only`                           | raw Tesseract                        | no           | synthetic-v1 (20)                      | 82.7%           | 30.0%             | $0.000593  |
| 3   | `cheap-only-norepair`                  | + line removal                       | no           | synthetic-v1 (20)                      | 92.7%           | 40.0%             | $0.000579  |
| 2   | `cheap-only`                           | + line removal                       | yes          | synthetic-v1 (20)                      | **97.3%**       | **85.0%**         | $0.000654  |
| 4   | `cheap-only-heldout`                   | + line removal                       | yes          | synthetic-heldout (12, never tuned on) | **97.7%**       | **91.7%**         | $0.000485  |
| 5   | `strong-only`                          | + line removal                       | yes          | synthetic-v1 (20)                      | 97.3%           | 85.0%             | $0.007213  |
| 10  | `cheap-only`                           | + line removal + row reading (psm 4) | yes          | synthetic-v1 (20)                      | **99.1%**       | **90.0%**         | $0.000473  |
| 11  | `cheap-only-heldout`                   | + line removal + row reading (psm 4) | yes          | synthetic-heldout (12)                 | **97.7%**       | **91.7%**         | $0.000364  |
| 12  | `strong-only`                          | + line removal + row reading (psm 4) | yes          | synthetic-v1 (20)                      | 99.1%           | 90.0%             | $0.007099  |
| 13  | `cheap-only`, 2 samples for confidence | + line removal + row reading (psm 4) | yes          | synthetic-v1 (20)                      | 99.1%           | 90.0%             | $0.001134  |
| 14  | `cascade-0.6`                          | + line removal + row reading (psm 4) | yes          | synthetic-v1 (20)                      | **100.0%**      | **100.0%**        | $0.001999  |
| 15  | `cascade-0.7`                          | + line removal + row reading (psm 4) | yes          | synthetic-v1 (20)                      | **100.0%**      | **100.0%**        | $0.001725  |
| 16  | `cascade-0.8`                          | + line removal + row reading (psm 4) | yes          | synthetic-v1 (20)                      | **100.0%**      | **100.0%**        | $0.003088  |
| 17  | `cascade-0.9`                          | + line removal + row reading (psm 4) | yes          | synthetic-v1 (20)                      | **100.0%**      | **100.0%**        | $0.003016  |
| 18  | `cheap-only`                           | + line removal + row reading (psm 4) | yes          | synthetic-scan (20)                    | 99.1%           | 90.0%             | $0.001238  |
| 20  | `cascade-0.6`                          | + line removal + row reading (psm 4) | yes          | synthetic-scan (20)                    | 99.1%           | 90.0%             | $0.003974  |
| 22  | `strong-only`                          | + line removal + row reading (psm 4) | yes          | synthetic-scan (20)                    | 99.1%           | 90.0%             | $0.007214  |
| 19  | `cheap-only`                           | + line removal + row reading (psm 4) | yes          | synthetic-heavy (20)                   | 54.5%           | 5.0%              | $0.001874  |
| 21  | `cascade-0.6`                          | + line removal + row reading (psm 4) | yes          | synthetic-heavy (20)                   | 56.4%           | 10.0%             | $0.010095  |
| 23  | `strong-only`                          | + line removal + row reading (psm 4) | yes          | synthetic-heavy (20)                   | 53.2%           | 5.0%              | $0.008264  |

Runs 1–4, 10, 11, 13, 18, 19 use `gpt-6-luna` (cheap tier), runs 5, 12, 22, 23 `gpt-6.1-sol` (strong tier), runs 14–17, 20, 21 both; all use prompt `extract-v1`, and the cascade's strong calls use `extract-v1-escalate`. Runs 2–4 are at git `6e2fcaf`, run 5 at `9b273da`, runs 10–11 at `015eccf`, run 12 at `8e5ff08`, run 13 at `02fdc0b`, runs 14–17 at `c413b8c`, runs 18–23 at `9a13cb6` (runs 10–23 use OCR `tesseract-5.3.0+lines.14cd4302+psm4`). Runs 12–17 are recorded as `-dirty` because of one uncommitted, unrelated `.gitignore` line (local handoff folders); no code differed from the cited commit. Runs 18–23 are clean. Runs 6–9 were deleted: 6–7 silently used a stale eval image (see W2D8b below), and 8–9 were re-run as 10–11 so the cited commit exists.

## Gate 1: does the cascade save cost at near-equal accuracy? (W2D14)

The plot drawn here at W2D14 (runs up to 29) has been redrawn from the current runs and moved to the re-run section below; the knee notes that follow are W2D14's.

**The knee**, the cheapest point before extra spend stops buying accuracy:

- **`synthetic-v1`: `cascade-0.7`** ($0.0017/doc, 100%). It's the cheapest config at the top accuracy; 0.8, 0.9 and strong-only cost more for nothing. The step up from cheap-only (99.1%) is two OCR-garbled GSTINs that the strong tier fixed once told why they were flagged.
- **`synthetic-scan`: `cheap-only`** ($0.0012/doc, 99.1%). Every config ties on accuracy, so the cheapest wins. `cascade-0.6` costs 3.2× more and fixes nothing. What it adds is flagging: 7 documents to review and 1 silent error, where cheap-only has 9 silent errors (2 fields and 7 line-item lists) and flags none.
- **`synthetic-heavy`: no knee.** Everything lands at 53–56%; the cascade is the most expensive point and the strong tier is the least accurate. The OCR text, not the model, is the limit.

**Verdict (draft).** Measured against strong-only, the cascade does what the thesis says: on clean and ordinarily scanned invoices `cascade-0.6/0.7` matches or beats strong-only's accuracy (100% vs 99.1% on `synthetic-v1`, 99.1% vs 99.1% on `synthetic-scan`) at 24–55% of its cost. But that comparison flatters it, because the cheap tier alone also matches strong-only on every set, at 16–23% of the cost. So the saving comes from the cheap model, not from the cascade. Against cheap-only, the cascade _adds_ cost (1.5–5.4×) for +0.9 points on `synthetic-v1` (two GSTINs fixed by telling the strong tier why they failed), none on `synthetic-scan`, and +1.9 on `synthetic-heavy` (to 56%). Its real value is routing errors to a human (silent errors 3 → 0 on `synthetic-v1`, 9 → 1 on `synthetic-scan`), and on bad scans it loses even that (73 errors pass unflagged, mostly missing values that score as confident). On 60 synthetic invoices, the honest claim is: _a cheap model with deterministic validators matches a strong model at a fifth of the cost; escalating with the failure reason fixes checksum-detectable errors; everything else is a review-routing problem, and bad OCR defeats every model._ By PLAN.md section 13, "saves meaningful cost at near-equal accuracy" is only true against a baseline the cheap tier already matches, so this draft reads Gate 1 as **not clearly passed** and leaves the decision (continue, or re-plan weeks 3–5 toward explaining why) to the project owner.

**Decision (2026-11-18, project owner): option C, a middle path** ([decision 010](decisions/010-gate1-middle-path.md)). The build order stays. The known confidence flaws (confident nulls, circular OCR agreement, a second cheap sample that never changed routing) are fixed as part of W3D19–W3D20 calibration and measured on `synthetic-v1` plus fresh noisy held-out sets. Gate 1 is re-run at the end of Week 3 and this verdict updated with whatever it shows.

## Gate 1 re-run with the calibration fixes (W3D21)

Same question, after decision 012 (missing values fail their check, the OCR signal is Tesseract's word confidence, the cheap tier asks once). Scalar field accuracy, cost per document, and wrong values that nothing flagged for review. All runs at `cc6e8ba`, except strong-only (runs 12, 22, 23), which the confidence changes don't touch.

![Cost per document vs scalar field accuracy, one panel per dataset](cost-vs-accuracy.svg)

The latest run of each config on the three original sets (`make plot` redraws it from `eval_runs`; drawn 2026-11-25 from runs 12–49: the `cascade-0.6` points and `synthetic-v1`'s 0.8 and 0.9 are the decision-012 re-runs 45–49 below). The held-out sets are in the table.

| Dataset                   | cheap-only               | cascade-0.7                                                     | strong-only              |
| ------------------------- | ------------------------ | --------------------------------------------------------------- | ------------------------ |
| `synthetic-v1`            | 99.1%, $0.00058 (run 30) | **100%**, $0.00311, 0 unflagged, review 4.2% of fields (run 35) | 99.1%, $0.00710 (run 12) |
| `synthetic-scan`          | 99.1%, $0.00066 (run 31) | 99.1%, $0.00408, 1 unflagged, review 9.2% (run 36)              | 99.1%, $0.00721 (run 22) |
| `synthetic-heavy`         | 57.7%, $0.00101 (run 32) | 57.3%, $0.00957, 17 unflagged, review 50.8% (run 38)            | 53.2%, $0.00826 (run 23) |
| `synthetic-scan-heldout`  | 93.6%, $0.00074 (run 33) | 95.5%, $0.00666, 2 unflagged, review 15.4% (run 37)             | 93.6%, $0.00749 (run 40) |
| `synthetic-heavy-heldout` | 40.5%, $0.00099 (run 34) | 36.8%, $0.01013, 19 unflagged, review 63.8% (run 41)            | 40.0%, $0.00762 (run 42) |

cascade-0.8 for comparison: `synthetic-scan` 99.1%, $0.00581, 0 unflagged, 13.8% escalated (run 39); `synthetic-heavy` 56.4%, $0.01124, 11 unflagged, review 57.5% (run 43). On ordinary scans it closes the last unflagged error for 1.4× the cost of 0.7; on bad scans it flags 6 more errors and costs more than strong-only.

The threshold 0.7 is the knee from the stored signals of runs 30–34. Wrong values passing unflagged are the same at 0.7 and 0.8 on clean and ordinary scans, while 0.8 doubles the escalations on clean invoices. 0.9 now escalates nearly every field, because one cheap sample tops out near 0.9.

**What changed since the first Gate 1.**

- **The cheap tier halved in cost at the same accuracy** (one sample): $0.00058 per clean invoice, 1/12 of strong-only.
- **Confidence now catches errors.** On bad scans, wrong values nothing flagged fell from 73 (run 21, old confidence) to 17 (run 38). From the stored signals, sending everything under 0.7 straight to review with no strong tier would leave 0 / 1 / 12 / 2 unflagged on v1 / scan / heavy / scan-heldout.
- **The cascade still doesn't add much accuracy over cheap-only:** +0.9 points on clean invoices and +1.9 on held-out scans, for 5–9× the cheap cost. On bad scans it costs more than strong-only and adds nothing, because the OCR text is the limit.

**Draft verdict.** Against strong-only, the cascade still matches or beats accuracy at 43–57% of the cost on clean and ordinary scans. Against cheap-only it doesn't save money: cheap-only is the saving, at 1/12 of strong-only and equal accuracy. The measured value of the system is the gate. Deterministic validators plus a now-calibrated confidence decide what a human must see: 4% of fields on clean invoices, 9–15% on scans, with 0–2 errors slipping through. The strong tier is an optional middle step that fixes checksum-detectable errors. By PLAN.md section 13 the cascade-saves-cost thesis is still **not clearly passed**. The honest headline is "a cheap model with validator-gated review matches a strong model at 1/12 of the cost, and routes 98–100% of its errors to a human". The decision is the project owner's.

**Decision (2026-11-19, project owner): option A.** Adopt that headline and continue to Week 4 (the review UI) as planned ([decision 013](decisions/013-gate1-rerun-headline.md)).

The held-out runs finished the table without changing the picture. Strong-only matches cheap-only on held-out scans (93.6%) at 10× the cost. On held-out bad scans no config passes 41%: the OCR text is the limit, and the cascade (run 41) costs the most there.

## Stale cascades re-run under decision 012 (W6D36)

The dashboard compares the latest run of each config. Five of them predated decision 012 (one
cheap sample, `expected_fields`, OCR confidence), so they were re-run on commit `a6695c2`:

| Run | Config         | Dataset         | Scalar accuracy | Document accuracy | Cost / doc | Fields escalated | Documents to review | Wrong, not flagged | Replaces |
| --- | -------------- | --------------- | --------------- | ----------------- | ---------- | ---------------- | ------------------- | ------------------ | -------- |
| 45  | `cascade-0.6` | synthetic-v1    | 100.0%          | 100.0%            | $0.001391  | 4/240            | 1/20                | 0                  | 14       |
| 46  | `cascade-0.8` | synthetic-v1    | 100.0%          | 100.0%            | $0.004588  | 20/240           | 14/20               | 0                  | 16       |
| 47  | `cascade-0.9` | synthetic-v1    | 99.5%           | 95.0%             | $0.008099  | 193/240          | 20/20               | 0                  | 17       |
| 48  | `cascade-0.6` | synthetic-scan  | 99.1%           | 90.0%             | $0.003070  | 15/240           | 6/20                | 1                  | 20       |
| 49  | `cascade-0.6` | synthetic-heavy | 60.9%           | 10.0%             | $0.007784  | 100/240          | 18/20               | 27                 | 21       |

Runs 48 and 49 record `a6695c2-dirty`: while they ran, an editor's Markdown formatter rewrote
this file (table padding, emphasis style, line endings). No code changed, so both ran exactly
`a6695c2`; they are cited with this note rather than re-run.

- **On clean invoices `cascade-0.6` now beats strong-only for a fifth of the price:** 100% vs
  99.1% at $0.0014 vs $0.0071 per document, sending 1 of 20 documents to review.
- **0.9 escalates almost everything** (193 of 240 fields) and costs more than strong-only.
- **On heavy noise a lower threshold flags less:** `cascade-0.6` lets 27 wrong fields through
  unflagged where 0.8 lets 11 (run 43). The threshold trades review load against silent errors,
  and that trade only bites on bad scans.

The Gate 1 headline (decision 013) is unchanged here; these runs only bring the dashboard's
comparison onto one confidence setup.

## Kubernetes demo: scale out, kill a worker, exactly once (W5D34)

`make demo-k8s` on the local kind cluster (Kubernetes 1.37, KEDA 2.21.0), app images from
commit `5e6b55b` (the demo scripts were not yet committed). Not an eval run: these are uploads
through the cluster's web/nginx entry point, checked against Postgres.

- 50 synthetic invoices (synthetic-v1 20, synthetic-scan 20, synthetic-heldout 10), uploaded in 17 s.
- KEDA scaled the worker 1 → 4 by t+18 s and to its maximum of 5 by t+44 s.
- At t+19 s one worker pod was SIGKILLed (grace 0) mid-job, on a document already `extracted`
  (its cascade step was running). RQ requeued the abandoned job (1 of 2 retries used) and it
  finished; it was the last of the 50, about 228 s after the kill (decision 017: the started-job
  entry expires 90 s after the last heartbeat, then the next registry cleanup requeues it).
- All 50 finished in 247 s: 14 `done`, 36 `needs_review`. Attempts: 50 cheap, 36 strong; no
  `(document_id, tier)` with two attempts, one final value per field.
- Model cost $0.248543 ($0.00497 per document; 72% of documents escalated, mostly the scan set).

An earlier try stopped at upload 20 of 50: the host port into kind (Docker Desktop forwarding)
reset one connection before nginx saw it. Uploads now retry transport errors.

## Browser correction to eval (W4D28)

Week 4's acceptance check: a reviewer fixes a field in the browser, and the next eval run scores against it.

- **The correction.** On upload `0001.pdf` (processed 2026-11-18), the reviewer corrected `buyer_name` from "Ks!= & Sons" to "Kale & Sons" in the field panel (W4D26). That wrote a `corrections` row and an `eval_cases` row with origin `correction`.
- **Run 44**, `cheap-only` on dataset `corrections`, at git `57fdd87`. It scored exactly that one case: predicted "Ks!= & Sons", expected "Kale & Sons", wrong. It cost $0.000661.
- **What it shows.** The loop works end to end. It also caught an error that confidence misses. Under today's scoring (decision 012), the cheap tier reads the bold "Kale" as "Ks!=" at **confidence 0.837**. That is above the ~0.8 trust line, so a cascade run would not route it to a human. The OCR misread is consistent, and the name check can't catch it: there is no validator for names. Only the human correction exposed it. This is one case, so it is a data point, not a rate.

How the run was made: `make eval` rebuilds the eval image, and that rebuild failed in Docker Desktop after 3.6 hours (the dependency install was slow, then the image export failed). So run 44 used the `eval-worker` image from that day's `make up`. It is the same Dockerfile, built after the last lockfile change, retagged as `hisaab-eval`. The command was `make eval`'s own, without `--build`. Source is bind-mounted, so the run used the committed tree; `ocr_engine` was `tesseract-5.3.0+lines.14cd4302+psm4`.

## Calibration: does confidence mean what it says? (W3D19)

Actual accuracy of the cheap tier's fields, bucketed by the confidence it gave them (the confidence the cascade routes on). Routed fields only: 11 scalars plus line items once, so 240 per run. Reprint any run's table with `python -m eval.runner report --run-id N` or `GET /eval/runs/{id}`.

| Confidence | `synthetic-v1` (run 13) | `synthetic-scan` (run 18) | `synthetic-heavy` (run 19) |
| ---------- | ----------------------- | ------------------------- | -------------------------- |
| below 0.5  | 0/1                     | 0/6 (0%)                  | 0/24 (0%)                  |
| 0.5–0.6    | 1/3                     | 11/13 (85%)               | 12/37 (32%)                |
| 0.6–0.7    | none                    | none                      | none                       |
| 0.7–0.8    | 4/4                     | 2/2                       | **9/57 (16%)**             |
| 0.8–0.9    | none                    | none                      | 2/8 (25%)                  |
| 0.9–1.0    | 232/232 (100%)          | 218/219 (99.5%)           | 104/114 (91%)              |

**Findings.**

- **High confidence holds up:** 0.9–1.0 is 100% and 99.5% correct on clean and ordinary scans, and still 91% on bad scans.
- **The middle of the scale lies on bad scans.** Fields scored 0.7–0.8 are right only 16% of the time (57 fields), worse than the 0.5–0.6 bucket (32%), so confidence isn't even monotonic. 0.7 is exactly "every validator passed and both samples agree, but the value isn't in the OCR text" (0.5 + 0.2). That is the confident-null trap from Gate 1: a missing value passes every validator that applies to it.
- **The scale is lumpy, not continuous.** The score is a weighted sum of three near-binary signals, so only a handful of values occur and some buckets stay empty. Each bucket is really one combination of signals.
- **Shifting weight toward validators (PLAN.md section 10's default remedy) would make this worse,** because the validator signal is what lifts these wrong values to 0.7. The fixes are decision 010's: a null in a field every invoice carries fails its check, and Tesseract's word confidence becomes an OCR-quality signal. They come in W3D20, measured on fresh noisy held-out sets rather than tuned on these.

**After the fixes (W3D20, [decision 012](decisions/012-calibration-fixes.md)).** Missing expected fields now fail their check, the OCR signal is Tesseract's word confidence, and the cheap tier asks once. On the fresh `synthetic-heavy-heldout`, the 0.7–0.8 bucket went from **0/63** correct to 1/10. Fields at 0.8 or above are 89% correct (66/74) on bad scans, 98.4% (193/196) on ordinary scans and 100% (219/219) on clean invoices, while only 19/166 bad-scan fields below 0.8 are correct. With one sample the trust line sits at 0.8 rather than 0.9, and cheap-tier cost halves. Full before/after table in decision 012.

## Bigger dataset: scanned and badly scanned invoices (W2D13)

Two new measurement sets (never tuned on), 20 invoices each across all four layouts, made by degrading rendered invoices the way scanning does: lower resolution, skew, blur, JPEG compression and a rubber stamp, all seeded (`eval/generator/noise.py`, `make seed-data`). Ground truth is the clean invoice's.

- **`synthetic-scan`** (seed 101): an office scanner. 150–200 dpi, up to 1.5° skew, light blur, a stamp on half the pages. OCR recall 70–96% by layout.
- **`synthetic-heavy`** (seed 202): a poor scan. 100–130 dpi, up to 4° skew, heavier blur, strong JPEG compression, always a stamp. OCR recall 32–62%. **This set stands in for public samples**: no permissively licensed, labelled Indian GST invoices were found (one candidate, MIDD, couldn't be checked and seems to hold real businesses' invoices; it's listed for a decision, not used).
- **`synthetic-scan-heldout`** (seed 303) and **`synthetic-heavy-heldout`** (seed 404), added in W3D20: the same two noise levels with fresh seeds, to measure the calibration fixes on invoices nothing was tuned on. OCR recall 44–90% and 17–59% by layout (`eval.ocr_recall`, which covers them since W7D49).

With `synthetic-v1` that's 60 documents. Each set is reported on its own:

|                          | v1: cheap | v1: cascade-0.6 | v1: strong | scan: cheap | scan: cascade-0.6 | scan: strong | heavy: cheap | heavy: cascade-0.6 | heavy: strong |
| ------------------------ | --------- | --------------- | ---------- | ----------- | ----------------- | ------------ | ------------ | ------------------ | ------------- |
| Run                      | 13        | 14              | 12         | 18          | 20                | 22           | 19           | 21                 | 23            |
| Scalar field accuracy    | 99.1%     | **100%**        | 99.1%      | 99.1%       | 99.1%             | 99.1%        | 54.5%        | 56.4%              | 53.2%         |
| Line item count correct  | 95%       | 95%             | 85%        | 65%         | 70%               | 70%          | 35%          | 20%                | 20%           |
| Cost per document        | $0.00113  | $0.00200        | $0.00710   | $0.00124    | $0.00397          | $0.00721     | $0.00187     | $0.01010           | $0.00826      |
| Documents escalated      | –         | 3/20            | –          | –           | 8/20              | –            | –            | 18/20              | –             |
| Documents needing review | –         | 1/20            | –          | –           | 7/20              | –            | –            | 17/20              | –             |
| Wrong and not flagged    | –         | 0               | –          | –           | 1                 | –            | –            | 73                 | –             |

What the new sets show:

- **On ordinary scans nothing beats the cheap tier.** All three configs score 99.1% on `synthetic-scan`. What noise breaks is line items (OCR loses table rows; neither model can rebuild them from the same text) and one IGST that OCR dropped entirely. The cascade correctly sends all of these to review but fixes none, at 3.2× cheap-only's cost.
- **On bad scans no model helps.** `synthetic-heavy` scores 53–56% whatever reads it; the strong tier alone is slightly _worse_ than the cheap tier. The information is gone from the OCR text before any model sees it.
- **On bad scans the cascade costs more than strong-only and still lets most errors through.** 18 of 20 documents escalate, each with many fields, so the strong call (the full OCR text plus long notes and many fields out) averages $0.0092 per document, more than a plain strong-only extraction ($0.0083). And 73 wrong values go out unflagged.
- **Why the cascade can't see these errors: missing values look confident.** About two thirds of the heavy-set errors are nulls (OCR lost the value; the model correctly says it isn't there). A null passes every validator that applies to it (only four fields are required), both cheap samples agree on it, and it scores 0.7, above a 0.6 threshold. The rest are wrong values copied from garbled OCR that "match" the OCR text, the same failure as one silent `seller_name` error on `synthetic-scan` ("oer Agencies" for "Mistry Agencies", under a stamp, at confidence 1.0). Fixing either is a change to the routing rules; it's proposed for a decision, not made here, because these sets are for measuring, not tuning.
- **Not yet run** (daily spend cap; each run checked its worst case against the remaining budget before starting): `cascade-0.7`, `0.8` and `0.9` on both new sets. (0.7 and 0.8 ran later, in the Gate 1 re-run: runs 36, 38, 39, 43.) On `synthetic-v1`, 0.7 escalated exactly what 0.6 did, and 0.8/0.9 cost more for no accuracy.

## First cascade runs (W2D11)

Cascade = cheap tier (2 samples) → escalate fields touched by a failed validator or below the threshold, with the reasons (decision 007) → strong tier for those fields only → re-validate → review whatever is still uncertain.

|                                  | cheap-only (run 13)        | cascade-0.6 (14) | cascade-0.7 (15) | cascade-0.8 (16) | cascade-0.9 (17) | strong-only (run 12) |
| -------------------------------- | -------------------------- | ---------------- | ---------------- | ---------------- | ---------------- | -------------------- |
| Scalar field accuracy            | 99.1%                      | **100%**         | **100%**         | **100%**         | **100%**         | 99.1%                |
| Line item count correct          | 95%                        | 95%              | 95%              | 90%              | 90%              | 85%                  |
| Cost per document                | $0.00113                   | $0.00200         | $0.00173         | $0.00309         | $0.00302         | $0.00710             |
| Fields escalated                 | –                          | 1.7%             | 1.7%             | 3.3%             | 3.3%             | –                    |
| Documents with any escalation    | –                          | 3/20             | 3/20             | 7/20             | 7/20             | –                    |
| Fields sent to review            | –                          | 0.8%             | 1.7%             | 3.8%             | 3.8%             | –                    |
| Documents needing review         | –                          | 1/20             | 3/20             | 7/20             | 7/20             | –                    |
| Wrong and not flagged for review | 2 GSTINs, 1 line-item list | 0                | 0                | 0                | 0                | –                    |

What happened, field by field:

- **The two OCR-garbled seller GSTINs (`0002`, `0015`) were fixed in every cascade run.** Their checksum failed, so they escalated, and told why ("length is 17, expected 15", "unknown state code 'LY'"), the strong tier returned the right GSTIN. Given the same OCR with `extract-v1`, the strong tier copied them wrong (run 12). The reason, not the stronger model, is what fixed them. At 0.6 they're accepted; at 0.7 and above their re-score (0.6: the corrected value isn't in the OCR text) sends them to review.
- **`0012`'s line items** (one item short) escalate in every run, come back still one short, and go to review. Nothing silently wrong reaches the output in any cascade run.
- **At 0.8 and 0.9, correct values the OCR matcher couldn't find (confidence 0.7) also escalate**: `0007`'s GSTIN and three invoices' line items. That doubles the documents escalated and the cost, buys no accuracy, and once makes things worse: `0003`'s correct 7 line items came back as 6 from the strong tier (it is worse at line items; run 12). The re-run totals check caught it and sent it to review.
- **The thresholds collapse in pairs.** Cheap confidences only take the values 0, 0.5, 0.7 and 1.0, so 0.6 and 0.7 escalate the same fields (they differ only in what goes to review) and so do 0.8 and 0.9. The 0.6/0.7 cost difference is run-to-run variation in tokens on identical routing.

**Against the baselines:** cascade-0.6/0.7 is 100% on scalar fields at $0.0017–0.0020 per document: about 3.5–4× cheaper than strong-only, which scores 99.1%. It is 1.5–1.8× the cost of cheap-only with two samples (run 13), and 3.7–4.2× cheap-only with one sample (run 10, $0.00047). Most of that is the second cheap sample, which never changed routing in these runs: at 0.6/0.7 only validator failures escalated.

**Caveats, before any of this goes in the Gate 1 verdict (W2D14):** 20 easy synthetic invoices; the whole accuracy gain is two GSTINs; strong-only was never given reasons (it can't be: the reasons come from the cheap pass). Run W2D13's larger, noisier dataset and the held-out set before trusting these numbers.

## Both baselines on current OCR (W2D9)

|                         | cheap-only (run 10) | strong-only (run 12) |
| ----------------------- | ------------------- | -------------------- |
| Scalar field accuracy   | 218/220 (99.1%)     | 218/220 (99.1%)      |
| Document accuracy       | 18/20 (90.0%)       | 18/20 (90.0%)        |
| Line item count correct | 19/20 (95.0%)       | 17/20 (85.0%)        |
| Cost per document       | $0.000473           | $0.007099 (15.0×)    |

Both tiers miss the same two scalar fields: `seller_gstin` on `0002` and `0015`, where the OCR text itself is wrong (`O0O7EDRPEO846V7ZF`, `LYHWCAY1558Z4ZM`) and both models copy it as printed. On line items the strong tier is worse: it misses `0012` like the cheap tier, plus `0003` and `0015`. **On synthetic-v1 the cascade has no accuracy to gain over cheap-only with the current prompt and OCR text; the only headroom is the two GSTINs, which need escalation to bring something new (the failure reason, or different evidence), not just a stronger model.**

## First look at confidence (W2D9)

Run 13 (git `02fdc0b`) is cheap-only with per-field confidence (decision 006): the cheap model answers twice so `model_signal` can measure agreement, which raises cost per document from $0.000473 (run 10) to $0.001134. Accuracy is unchanged (the first answer is the one scored). All 260 checks (11 scalar fields plus line-item count and sum, 20 documents) by confidence:

| Confidence | Checks | Correct    |
| ---------- | ------ | ---------- |
| 1.0        | 248    | 248 (100%) |
| 0.7        | 7      | 7 (100%)   |
| 0.5        | 3      | 1          |
| 0.0        | 2      | 0          |

Every error scores 0.5 or less: the two OCR-garbled seller GSTINs (checksum fails; found in OCR; samples agree → 0.5) and `0012`'s line items (sum check fails, items not all in OCR, samples disagree → 0.0). The 0.7s are correct values the OCR matcher couldn't find (one GSTIN with an OCR-inserted character, three invoices' line items). At an escalation threshold of 0.8, 12 of 260 checks (4.6%) would escalate and all 4 errors would be among them. The catch is in the baselines above: the strong tier gets the same GSTINs wrong, so catching an error is not the same as fixing it. Twenty easy synthetic invoices make this a sanity check, not a calibration; the real calibration table comes in W3 on the larger dataset.

## OCR reading order (W2D8b)

Tesseract's default page segmentation (mode 3) read some bordered tables column by column and dropped the compact layout's seller/buyer lines. Mode 4 ("single column of variable-size text") reads rows left to right. A new `rows` group in `eval.ocr_recall` counts a line item only if its description, quantity and amount land on one OCR line:

| Set                          | Mode 3: rows | Mode 4: rows                | Mode 6: rows                     |
| ---------------------------- | ------------ | --------------------------- | -------------------------------- |
| synthetic-v1 / classic       | 35%          | **100%**                    | 100%                             |
| synthetic-v1 / compact       | 74%          | **80%** (header 92% → 100%) | 23% (line items collapse to 51%) |
| synthetic-v1 / modern        | 100%         | 100%                        | 100%                             |
| synthetic-heldout / bordered | 52%          | **90%**                     | 96%                              |

Mode 6 reads bordered tables slightly better but breaks the compact layout, so mode 4 is the default. Removing dashed/dotted borders too was tried and not adopted: joining dash gaps also erased slivers of every text line (recall below 25%).

|                              | synthetic-v1, before (run 2) | synthetic-v1, after (run 10) | held-out, before (run 4) | held-out, after (run 11) |
| ---------------------------- | ---------------------------- | ---------------------------- | ------------------------ | ------------------------ |
| Scalar field accuracy        | 97.3%                        | **99.1%**                    | 97.7%                    | 97.7%                    |
| Document accuracy            | 85.0%                        | **90.0%**                    | 91.7%                    | 91.7%                    |
| Line item count correct      | 80.0%                        | **95.0%**                    | 83.3%                    | **91.7%**                |
| `seller_name` / `buyer_name` | 95% / 95%                    | **100% / 100%**              | 100% / 100%              | 100% / 100%              |
| Cost per document            | $0.000654                    | $0.000473                    | $0.000485                | $0.000364                |

By layout (run 10): classic 100%, modern 98.7%, compact 98.5% (was 92.4%). What's left on synthetic-v1: two seller GSTINs and one invoice's line items; on the held-out set, one invoice's totals.

**Eval integrity.** Two runs (since deleted) silently used a stale eval image that still contained a reverted experiment, and its garbled OCR was cached under the correct code's name. The eval service now mounts the source instead of baking it in, `make eval` rebuilds, the OCR engine name includes a fingerprint of the preprocessing code so cached OCR from other code is never reused, and every run records its OCR engine (shown in the report header above).

## Both baselines (W2D8)

|                         | cheap-only (run 2) | strong-only (run 5) |
| ----------------------- | ------------------ | ------------------- |
| Scalar field accuracy   | 214/220 (97.3%)    | 214/220 (97.3%)     |
| Document accuracy       | 17/20 (85.0%)      | 17/20 (85.0%)       |
| Line item count correct | 16/20 (80.0%)      | 14/20 (70.0%)       |
| Cost per document       | $0.000654          | $0.007213 (11.0×)   |

Per field, the two runs are identical: `seller_name`, `buyer_name` 95%; `seller_gstin` 85%; `buyer_gstin` 95%; everything else 100%. **The strong tier gets exactly the same scalar fields wrong, at 11 times the cost.**

**Why: the remaining misses are in the OCR text, not in the reading of it.**

- `0009` (compact layout): the seller and buyer lines are missing from the OCR text entirely. This layout uses short dashed borders, too short to count as lines for removal, and Tesseract drops the rows around them. Both tiers correctly return null for all four party fields.
- `0002`, `0015`: the GSTIN as OCR'd (`O0O7EDRPEO846V7ZF`, `LYHWCAY1558Z4ZM`) can't be repaired, and both tiers copy it as printed, as the prompt instructs ("copy GSTINs exactly, even if they look wrong").
- Line items (`0004`, `0012`, `0016` for both; `0003`, `0015` strong only): Tesseract reads some bordered tables column by column (all descriptions, then all HSN codes, then amounts, with most quantities lost), so rows can't be reassembled reliably.

**Implication for the cascade (W2D10).** Escalating a field to the strong tier with the same OCR text and the same prompt can't fix these misses; it only adds cost. Escalation needs to give the strong tier something the cheap tier didn't have: at least the reason for escalation (e.g. "this GSTIN fails its checksum; OCR may have confused look-alike characters"), and possibly different evidence (the page image for the escalated fields, or better OCR reading order). This is the main design question for W2D10 and Gate 1.

## OCR fixes (W2D0)

Decision 005. Two changes, measured separately.

**OCR recall** (share of true values that appear in the OCR text at all; free, no model calls, `python -m eval.ocr_recall`):

| Set                                                           | Raw Tesseract | + table-line removal |
| ------------------------------------------------------------- | ------------- | -------------------- |
| synthetic-v1 / classic (bordered)                             | 51.4%         | **97.2%**            |
| synthetic-v1 / modern                                         | 96.6%         | 95.8%¹               |
| synthetic-v1 / compact                                        | 90.2%         | 90.2%                |
| synthetic-heldout / bordered (varied styles, measured once)   | 78.0%         | **90.2%**            |
| external / Kaggle (8 third-party invoices, thin grey borders) | 100%          | 100%                 |

¹ Not a real regression: raw Tesseract read one GSTIN as `O09YQYTC3027C7ZV` (wrong, but containing the true value as a substring); with line removal it reads `O9YQYTC3027C7ZV` (one look-alike off, which the GSTIN repair fixes).

**Extraction accuracy by layout** (synthetic-v1, scalar fields):

| Layout             | Run 1: baseline | Run 3: + line removal | Run 2: + GSTIN repair |
| ------------------ | --------------- | --------------------- | --------------------- |
| classic (bordered) | 68.8%           | 96.1%                 | **100.0%**            |
| modern             | 93.5%           | 93.5%                 | **98.7%**             |
| compact            | 86.4%           | 87.9%                 | **92.4%**             |

Line removal fixes the bordered layout's totals and line items; GSTIN repair takes `seller_gstin` from 60% to 85% and `buyer_gstin` from 70% to 95% (runs 3 → 2), lifting document accuracy from 40% to 85%. Cost per document is unchanged within noise.

**What's left in run 2** (6 scalar misses, 4 line-item-count misses): one compact invoice where the model returned null for all four party fields; two GSTINs repair can't fix (`O0O7EDRPE…`, 17 characters of OCR noise; `LYHWCAY…`, `Y` for `9` isn't a look-alike), both flagged by the GSTIN validator; and three invoices where the model listed fewer line items than printed. These are what the strong tier and the cascade (W2D8+) are for.

## Baseline: cheap-only (W1D7, before the OCR fixes)

**Run 1** · config `cheap-only` (`gpt-6-luna`, prompt `extract-v1`, Tesseract 5.3.0 OCR) · git `684aa10` · 2026-11-17 · dataset `synthetic-v1` (20 synthetic invoices, 3 layouts)

| Metric                                           | Value           |
| ------------------------------------------------ | --------------- |
| Documents                                        | 20              |
| Scalar field accuracy                            | 182/220 (82.7%) |
| Document accuracy (all 11 scalar fields correct) | 6/20 (30.0%)    |
| Line item count correct                          | 11/20 (55.0%)   |
| Line items sum to taxable total (±1.00)          | 11/20 (55.0%)   |
| Total cost                                       | $0.011858       |
| Cost per document                                | $0.000593       |

| Field            | Correct | Accuracy |
| ---------------- | ------- | -------- |
| `invoice_number` | 20/20   | 100.0%   |
| `invoice_date`   | 20/20   | 100.0%   |
| `seller_name`    | 19/20   | 95.0%    |
| `seller_gstin`   | 12/20   | 60.0%    |
| `buyer_name`     | 19/20   | 95.0%    |
| `buyer_gstin`    | 14/20   | 70.0%    |
| `taxable_total`  | 14/20   | 70.0%    |
| `cgst`           | 16/20   | 80.0%    |
| `sgst`           | 16/20   | 80.0%    |
| `igst`           | 17/20   | 85.0%    |
| `grand_total`    | 15/20   | 75.0%    |

By layout (scalar field accuracy):

| Layout                                     | Documents | Scalar accuracy | GSTINs correct |
| ------------------------------------------ | --------- | --------------- | -------------- |
| classic (bordered table, ₹, lakh grouping) | 7         | 53/77 (68.8%)   | 11/14          |
| modern (plain table, Rs.)                  | 7         | 72/77 (93.5%)   | 9/14           |
| compact (dense, INR)                       | 6         | 57/66 (86.4%)   | 6/12           |

### What the misses are

The errors trace to OCR, not to the model's reading of the text:

- **Bordered tables.** On the `classic` layout, Tesseract garbles the grid-lined line-item table and drops the totals box entirely. The model then correctly returns null instead of inventing totals. This alone explains most missing `taxable_total`, tax and `grand_total` values and most line-item misses.
- **GSTIN characters.** Tesseract confuses look-alike characters (`O`↔`0`, `I`↔`1`, `J`→`)`), on every layout. GSTIN accuracy is 60–70%. The GSTIN checksum validator fails on these, so the cascade (W2) will escalate them. Whether the strong tier can recover them from the same OCR text is an open question for W2D8.

Caveat: synthetic invoices flatter models (PLAN.md section 10); public samples arrive in W2D13 and are reported separately.
