# Results

Every number here comes from an `eval_runs` row; rerun with `make eval CONFIG=eval/configs/<name>.yaml` and print any run with `python -m eval.runner report --run-id N`. Accuracy is normalized exact match (PLAN.md section 6). Costs use `config/prices.yaml` (decision 004).

## Summary so far

| Run | Config | OCR | GSTIN repair | Dataset | Scalar accuracy | Document accuracy | Cost / doc |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `cheap-only` | raw Tesseract | no | synthetic-v1 (20) | 82.7% | 30.0% | $0.000593 |
| 3 | `cheap-only-norepair` | + line removal | no | synthetic-v1 (20) | 92.7% | 40.0% | $0.000579 |
| 2 | `cheap-only` | + line removal | yes | synthetic-v1 (20) | **97.3%** | **85.0%** | $0.000654 |
| 4 | `cheap-only-heldout` | + line removal | yes | synthetic-heldout (12, never tuned on) | **97.7%** | **91.7%** | $0.000485 |
| 5 | `strong-only` | + line removal | yes | synthetic-v1 (20) | 97.3% | 85.0% | $0.007213 |
| 10 | `cheap-only` | + line removal + row reading (psm 4) | yes | synthetic-v1 (20) | **99.1%** | **90.0%** | $0.000473 |
| 11 | `cheap-only-heldout` | + line removal + row reading (psm 4) | yes | synthetic-heldout (12) | **97.7%** | **91.7%** | $0.000364 |
| 12 | `strong-only` | + line removal + row reading (psm 4) | yes | synthetic-v1 (20) | 99.1% | 90.0% | $0.007099 |
| 13 | `cheap-only`, 2 samples for confidence | + line removal + row reading (psm 4) | yes | synthetic-v1 (20) | 99.1% | 90.0% | $0.001134 |

Runs 1–4, 10, 11, 13 use `gpt-6-luna` (cheap tier), runs 5 and 12 `gpt-6.1-sol` (strong tier); all use prompt `extract-v1`. Runs 2–4 are at git `6e2fcaf`, run 5 at `9b273da`, runs 10–11 at `015eccf`, run 12 at `8e5ff08`, run 13 at `02fdc0b` (runs 10–13 use OCR `tesseract-5.3.0+lines.14cd4302+psm4`). Runs 6–9 were deleted: 6–7 silently used a stale eval image (see W2D8b below), and 8–9 were re-run as 10–11 so the cited commit exists.

## Both baselines on current OCR (W2D9)

| | cheap-only (run 10) | strong-only (run 12) |
| --- | --- | --- |
| Scalar field accuracy | 218/220 (99.1%) | 218/220 (99.1%) |
| Document accuracy | 18/20 (90.0%) | 18/20 (90.0%) |
| Line item count correct | 19/20 (95.0%) | 17/20 (85.0%) |
| Cost per document | $0.000473 | $0.007099 (15.0×) |

Both tiers miss the same two scalar fields: `seller_gstin` on `0002` and `0015`, where the OCR text itself is wrong (`O0O7EDRPEO846V7ZF`, `LYHWCAY1558Z4ZM`) and both models copy it as printed. On line items the strong tier is worse: it misses `0012` like the cheap tier, plus `0003` and `0015`. **On synthetic-v1 the cascade has no accuracy to gain over cheap-only with the current prompt and OCR text; the only headroom is the two GSTINs, which need escalation to bring something new (the failure reason, or different evidence), not just a stronger model.**

## First look at confidence (W2D9)

Run 13 (git `02fdc0b`) is cheap-only with per-field confidence (decision 006): the cheap model answers twice so `model_signal` can measure agreement, which raises cost per document from $0.000473 (run 10) to $0.001134. Accuracy is unchanged (the first answer is the one scored). All 260 checks (11 scalar fields plus line-item count and sum, 20 documents) by confidence:

| Confidence | Checks | Correct |
| --- | --- | --- |
| 1.0 | 248 | 248 (100%) |
| 0.7 | 7 | 7 (100%) |
| 0.5 | 3 | 1 |
| 0.0 | 2 | 0 |

Every error scores 0.5 or less: the two OCR-garbled seller GSTINs (checksum fails; found in OCR; samples agree → 0.5) and `0012`'s line items (sum check fails, items not all in OCR, samples disagree → 0.0). The 0.7s are correct values the OCR matcher couldn't find (one GSTIN with an OCR-inserted character, three invoices' line items). At an escalation threshold of 0.8, 12 of 260 checks (4.6%) would escalate and all 4 errors would be among them. The catch is in the baselines above: the strong tier gets the same GSTINs wrong, so catching an error is not the same as fixing it. Twenty easy synthetic invoices make this a sanity check, not a calibration; the real calibration table comes in W3 on the larger dataset.

## OCR reading order (W2D8b)

Tesseract's default page segmentation (mode 3) read some bordered tables column by column and dropped the compact layout's seller/buyer lines. Mode 4 ("single column of variable-size text") reads rows left to right. A new `rows` group in `eval.ocr_recall` counts a line item only if its description, quantity and amount land on one OCR line:

| Set | Mode 3: rows | Mode 4: rows | Mode 6: rows |
| --- | --- | --- | --- |
| synthetic-v1 / classic | 35% | **100%** | 100% |
| synthetic-v1 / compact | 74% | **80%** (header 92% → 100%) | 23% (line items collapse to 51%) |
| synthetic-v1 / modern | 100% | 100% | 100% |
| synthetic-heldout / bordered | 52% | **90%** | 96% |

Mode 6 reads bordered tables slightly better but breaks the compact layout, so mode 4 is the default. Removing dashed/dotted borders too was tried and not adopted: joining dash gaps also erased slivers of every text line (recall below 25%).

| | synthetic-v1, before (run 2) | synthetic-v1, after (run 10) | held-out, before (run 4) | held-out, after (run 11) |
| --- | --- | --- | --- | --- |
| Scalar field accuracy | 97.3% | **99.1%** | 97.7% | 97.7% |
| Document accuracy | 85.0% | **90.0%** | 91.7% | 91.7% |
| Line item count correct | 80.0% | **95.0%** | 83.3% | **91.7%** |
| `seller_name` / `buyer_name` | 95% / 95% | **100% / 100%** | 100% / 100% | 100% / 100% |
| Cost per document | $0.000654 | $0.000473 | $0.000485 | $0.000364 |

By layout (run 10): classic 100%, modern 98.7%, compact 98.5% (was 92.4%). What's left on synthetic-v1: two seller GSTINs and one invoice's line items; on the held-out set, one invoice's totals.

**Eval integrity.** Two runs (since deleted) silently used a stale eval image that still contained a reverted experiment, and its garbled OCR was cached under the correct code's name. The eval service now mounts the source instead of baking it in, `make eval` rebuilds, the OCR engine name includes a fingerprint of the preprocessing code so cached OCR from other code is never reused, and every run records its OCR engine (shown in the report header above).

## Both baselines (W2D8)

| | cheap-only (run 2) | strong-only (run 5) |
| --- | --- | --- |
| Scalar field accuracy | 214/220 (97.3%) | 214/220 (97.3%) |
| Document accuracy | 17/20 (85.0%) | 17/20 (85.0%) |
| Line item count correct | 16/20 (80.0%) | 14/20 (70.0%) |
| Cost per document | $0.000654 | $0.007213 (11.0×) |

Per field, the two runs are identical: `seller_name`, `buyer_name` 95%; `seller_gstin` 85%; `buyer_gstin` 95%; everything else 100%. **The strong tier gets exactly the same scalar fields wrong, at 11 times the cost.**

**Why: the remaining misses are in the OCR text, not in the reading of it.**

- `0009` (compact layout): the seller and buyer lines are missing from the OCR text entirely. This layout uses short dashed borders, too short to count as lines for removal, and Tesseract drops the rows around them. Both tiers correctly return null for all four party fields.
- `0002`, `0015`: the GSTIN as OCR'd (`O0O7EDRPEO846V7ZF`, `LYHWCAY1558Z4ZM`) can't be repaired, and both tiers copy it as printed, as the prompt instructs ("copy GSTINs exactly, even if they look wrong").
- Line items (`0004`, `0012`, `0016` for both; `0003`, `0015` strong only): Tesseract reads some bordered tables column by column (all descriptions, then all HSN codes, then amounts, with most quantities lost), so rows can't be reassembled reliably.

**Implication for the cascade (W2D10).** Escalating a field to the strong tier with the same OCR text and the same prompt can't fix these misses; it only adds cost. Escalation needs to give the strong tier something the cheap tier didn't have: at least the reason for escalation (e.g. "this GSTIN fails its checksum; OCR may have confused look-alike characters"), and possibly different evidence (the page image for the escalated fields, or better OCR reading order). This is the main design question for W2D10 and Gate 1.

## OCR fixes (W2D0)

Decision 005. Two changes, measured separately.

**OCR recall** (share of true values that appear in the OCR text at all; free, no model calls, `python -m eval.ocr_recall`):

| Set | Raw Tesseract | + table-line removal |
| --- | --- | --- |
| synthetic-v1 / classic (bordered) | 51.4% | **97.2%** |
| synthetic-v1 / modern | 96.6% | 95.8%¹ |
| synthetic-v1 / compact | 90.2% | 90.2% |
| synthetic-heldout / bordered (varied styles, measured once) | 78.0% | **90.2%** |
| external / Kaggle (8 third-party invoices, thin grey borders) | 100% | 100% |

¹ Not a real regression: raw Tesseract read one GSTIN as `O09YQYTC3027C7ZV` (wrong, but containing the true value as a substring); with line removal it reads `O9YQYTC3027C7ZV` (one look-alike off, which the GSTIN repair fixes).

**Extraction accuracy by layout** (synthetic-v1, scalar fields):

| Layout | Run 1: baseline | Run 3: + line removal | Run 2: + GSTIN repair |
| --- | --- | --- | --- |
| classic (bordered) | 68.8% | 96.1% | **100.0%** |
| modern | 93.5% | 93.5% | **98.7%** |
| compact | 86.4% | 87.9% | **92.4%** |

Line removal fixes the bordered layout's totals and line items; GSTIN repair takes `seller_gstin` from 60% to 85% and `buyer_gstin` from 70% to 95% (runs 3 → 2), lifting document accuracy from 40% to 85%. Cost per document is unchanged within noise.

**What's left in run 2** (6 scalar misses, 4 line-item-count misses): one compact invoice where the model returned null for all four party fields; two GSTINs repair can't fix (`O0O7EDRPE…`, 17 characters of OCR noise; `LYHWCAY…`, `Y` for `9` isn't a look-alike), both flagged by the GSTIN validator; and three invoices where the model listed fewer line items than printed. These are what the strong tier and the cascade (W2D8+) are for.

## Baseline: cheap-only (W1D7, before the OCR fixes)

**Run 1** · config `cheap-only` (`gpt-6-luna`, prompt `extract-v1`, Tesseract 5.3.0 OCR) · git `684aa10` · 2026-11-17 · dataset `synthetic-v1` (20 synthetic invoices, 3 layouts)

| Metric | Value |
| --- | --- |
| Documents | 20 |
| Scalar field accuracy | 182/220 (82.7%) |
| Document accuracy (all 11 scalar fields correct) | 6/20 (30.0%) |
| Line item count correct | 11/20 (55.0%) |
| Line items sum to taxable total (±1.00) | 11/20 (55.0%) |
| Total cost | $0.011858 |
| Cost per document | $0.000593 |

| Field | Correct | Accuracy |
| --- | --- | --- |
| `invoice_number` | 20/20 | 100.0% |
| `invoice_date` | 20/20 | 100.0% |
| `seller_name` | 19/20 | 95.0% |
| `seller_gstin` | 12/20 | 60.0% |
| `buyer_name` | 19/20 | 95.0% |
| `buyer_gstin` | 14/20 | 70.0% |
| `taxable_total` | 14/20 | 70.0% |
| `cgst` | 16/20 | 80.0% |
| `sgst` | 16/20 | 80.0% |
| `igst` | 17/20 | 85.0% |
| `grand_total` | 15/20 | 75.0% |

By layout (scalar field accuracy):

| Layout | Documents | Scalar accuracy | GSTINs correct |
| --- | --- | --- | --- |
| classic (bordered table, ₹, lakh grouping) | 7 | 53/77 (68.8%) | 11/14 |
| modern (plain table, Rs.) | 7 | 72/77 (93.5%) | 9/14 |
| compact (dense, INR) | 6 | 57/66 (86.4%) | 6/12 |

### What the misses are

The errors trace to OCR, not to the model's reading of the text:

- **Bordered tables.** On the `classic` layout, Tesseract garbles the grid-lined line-item table and drops the totals box entirely. The model then correctly returns null instead of inventing totals. This alone explains most missing `taxable_total`, tax and `grand_total` values and most line-item misses.
- **GSTIN characters.** Tesseract confuses look-alike characters (`O`↔`0`, `I`↔`1`, `J`→`)`), on every layout. GSTIN accuracy is 60–70%. The GSTIN checksum validator fails on these, so the cascade (W2) will escalate them. Whether the strong tier can recover them from the same OCR text is an open question for W2D8.

Caveat: synthetic invoices flatter models (PLAN.md section 10); public samples arrive in W2D13 and are reported separately.
