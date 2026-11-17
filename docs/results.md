# Results

Every number here comes from an `eval_runs` row; rerun with `make eval CONFIG=eval/configs/<name>.yaml` and print any run with `python -m eval.runner report --run-id N`. Accuracy is normalized exact match (PLAN.md section 6). Costs use `config/prices.yaml` (decision 004).

## Summary so far

| Run | Config | OCR | GSTIN repair | Dataset | Scalar accuracy | Document accuracy | Cost / doc |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `cheap-only` | raw Tesseract | no | synthetic-v1 (20) | 82.7% | 30.0% | $0.000593 |
| 3 | `cheap-only-norepair` | + line removal | no | synthetic-v1 (20) | 92.7% | 40.0% | $0.000579 |
| 2 | `cheap-only` | + line removal | yes | synthetic-v1 (20) | **97.3%** | **85.0%** | $0.000654 |
| 4 | `cheap-only-heldout` | + line removal | yes | synthetic-heldout (12, never tuned on) | **97.7%** | **91.7%** | $0.000485 |

All runs use `gpt-6-luna` and prompt `extract-v1`. Runs 2–4 are at git `6e2fcaf`.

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
