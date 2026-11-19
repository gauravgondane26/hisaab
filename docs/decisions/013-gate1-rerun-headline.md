# 013: Gate 1 re-run outcome: review-gated cheap model as the headline (option A)

**Context.** Decision 010 re-ran Gate 1 at the end of Week 3, after the calibration fixes (decision 012). Results (`docs/results.md`, "Gate 1 re-run"):
- The cheap tier alone now costs 1/12 of strong-only at equal accuracy on clean and ordinarily scanned invoices.
- Confidence now flags errors: on bad scans, wrong values nothing flagged fell from 73 to 17.
- The cascade still adds only 1–2 points over cheap-only, for 5–9× the cheap cost, and costs more than strong-only on bad scans.

Read against PLAN.md section 13, "the cascade saves meaningful cost at near-equal accuracy" is still not clearly passed.

**Choice.** Option A, chosen by the project owner on 2026-11-19.
- **The headline:** *a cheap model with validator-gated review matches a strong model at 1/12 of the cost, and routes 98–100% of its errors to a human*.
- **The build order continues** with Week 4 (the review UI), which is the part of the system the numbers support.
- **The strong tier stays** as an optional middle step: it fixes checksum-detectable errors, but isn't the cost story.

**Why.** The measured value is the gate: validators plus a calibrated confidence decide what a human must see. That is 4% of fields on clean invoices and 9–15% on scans, with 0–2 errors slipping through. The review UI is where that value becomes visible. The cost and OCR experiments listed in decision 010 (per-tier reasoning effort, cropped OCR context, scan preprocessing) stay optional side work.

**Completed afterwards** (runs 39–43): strong-only matches cheap-only on held-out scans at 10× the cost. On held-out bad scans no config passes 41%, and the cascade costs the most. cascade-0.8 closes the last unflagged error on ordinary scans for 1.4× the cost of 0.7. Nothing contradicts the decision.
