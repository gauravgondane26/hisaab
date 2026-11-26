# 010: Gate 1 outcome: keep the build order, centre Week 3 on calibration (option C)

**Context.** Gate 1 (PLAN.md section 13, W2D14) asks whether the cascade saves meaningful cost at near-equal accuracy. The draft verdict in `docs/results.md` was **not clearly passed**: the cascade beats strong-only (equal or better accuracy at 24–55% of its cost), but cheap-only already matches strong-only on every dataset at about a fifth of the cost, so the saving is the cheap model's. What the cascade adds over cheap-only is fixing validator-detectable errors (two GSTINs, fixed because the strong tier was told why they failed) and routing errors to review (silent errors 3 → 0 on `synthetic-v1`, 9 → 1 on `synthetic-scan`). On `synthetic-heavy` it fails at both: 73 wrong values pass unflagged, about two-thirds of them nulls that score 0.6–0.7. The three options put to the project owner were (A) continue as planned, (B) re-plan weeks 3–5 toward explaining why, or (C) a middle path.

**Choice.** Option C, chosen by the project owner on 2026-11-18.
1. **Weeks 3–5 keep their build order.** W3D15–W3D18 (corrections, eval cases, eval endpoints, eval on demand) don't depend on the confidence formula and go ahead now.
2. **The confidence fixes join W3D19–W3D20 calibration.** These are proposals 4a, 4b and 4d from the Week 2 report:
   - a null in a field every GST invoice carries (`seller_name`, `buyer_name`, `buyer_gstin`, `taxable_total`) counts as a failed check;
   - Tesseract's per-word confidence (already in `ocr.json`) becomes an OCR-quality signal, because `ocr_agreement` is circular when the model copies garbled OCR;
   - the cheap tier drops to one sample unless calibration shows the second earns its cost.

   Each fix is measured on `synthetic-v1` plus a fresh noisy held-out set (new seeds), never tuned on `synthetic-scan` or `synthetic-heavy`.
3. **Gate 1 is re-run at the end of Week 3** with the fixed confidence (cheap-only, strong-only and the cascade at the knee, on every dataset), and the verdict in `docs/results.md` is updated either way.
4. **Cost and OCR work goes on side branches, when the daily budget allows.** That means per-tier `reasoning_effort` (reasoning was 88–94% of output tokens in the live strong escalations), cropped OCR context for escalated fields, skipping the strong tier when most fields escalate (4c), and scan preprocessing. None of it blocks the build order.

**Why.** The project's strongest honest story is "deterministic validators decide what a human must see", with model escalation a smaller part of it. That story rests on calibration, which W3D19–W3D20 already schedules. Re-planning everything (B) would stall the correction loop, which the review UI (W4) and the "corrections become eval cases" claim both need. Continuing unchanged (A) would leave the known confidence flaws (confident nulls, circular OCR agreement) in the numbers the write-up reports. Whatever the re-run shows, the README reports it as measured: no forced savings number.

**Outcome.** Gate 1 was re-run at the end of Week 3 as planned; see decision 013.
