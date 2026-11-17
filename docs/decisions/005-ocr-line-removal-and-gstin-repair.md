# 005: Remove table lines before OCR; repair GSTIN look-alikes with the checksum

**Context.** The W1D7 baseline (eval run 1) showed OCR, not the model, capping accuracy: on the bordered `classic` layout Tesseract lost the line-item table and totals box (OCR recall 51%), and on every layout it confused look-alike GSTIN characters (`O`/`0`, `I`/`1`, `J`/`)`). PLAN.md section 15 says to revisit OCR when it is clearly the bottleneck. Fixing it before W2D8 keeps the cascade comparison about models, not OCR.

**Choice.**
1. **Table-line removal** (`hisaab_worker.preprocess.remove_table_lines`, the default for `TesseractEngine`). Morphological opening finds strokes at least 1/40 of the page long; connected components thicker than 1/250 of the page width are kept as text (protects bold headings). The rest is painted white before OCR. Thresholds are relative to page size; nothing refers to our templates. Adds `opencv-python-headless`.
2. **GSTIN repair** (`hisaab_validators.gstin.repair_gstin`, on by default, `gstin_repair` in eval configs). Forced swaps for characters that can't fit their position (letter where a digit belongs, symbols), one stray character dropped from 16-character reads, and a speculative look-alike swap only at the check position and only when other noise is present. Repair happens only when exactly one fewest-change candidate passes the checksum; the value before repair is recorded in `raw_output.gstin_repairs`.

**Why these and how we guarded against fooling ourselves.**
- Line removal was tuned only on `synthetic-v1` and checked once at the end on a held-out set with table styles it never saw (`synthetic-heldout`: 1–4 px, black to light grey, solid/dotted/double, grid or horizontal rules), plus 8 third-party invoices (Kaggle, thin grey borders) as a regression guard. OCR recall: `classic` 51.4% → 97.2%, held-out 78.0% → 90.2%, `modern`/`compact`/Kaggle unchanged.
- Allowing speculative GSTIN swaps everywhere repaired 1.5% of random corruptions into a *different* valid GSTIN, which the validator could then no longer catch. The guarded rule brings that to 0.07% (2/3,000) while fixing all 9 real misreads from the baseline and 88% of simulated look-alike errors, never wrongly.
- The repair's effect is measured separately (eval run 2 with it vs run 3 without), so results never mix the two changes.

**Known limits.** Double and dotted borders still cost some recall (held-out totals 95%, line items 94%). GSTIN reads with non-look-alike errors (`Y` for `9`) or several stray characters stay unrepaired and are left for the validator to flag. Everything here is still synthetic; real invoices (W2D13, and the user's own in the gitignored `eval/datasets/private/`) are the real test.
