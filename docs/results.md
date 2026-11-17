# Results

Every number here comes from an `eval_runs` row; rerun with `make eval CONFIG=eval/configs/<name>.yaml` and print any run with `python -m eval.runner report --run-id N`. Accuracy is normalized exact match (PLAN.md section 6). Costs use `config/prices.yaml` (decision 004).

## Baseline: cheap-only (W1D7)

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
