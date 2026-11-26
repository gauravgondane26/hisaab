# 007: Cascade routing: what escalates, what the strong tier is told, how fields are accepted

**Status.** Choices 1–4 still hold. The threshold consequences at the end assume two cheap samples and a found / not-found OCR signal, both replaced by decision 012: with one sample an agreeing field tops out near 0.9, the trust line is about 0.8, and "two readings disagreed" no longer occurs.

**Context.** PLAN.md section 7 steps 4–5: escalate fields below `ESCALATION_THRESHOLD` or implicated in a failed validator (plus the cross-check set for cross-field failures), re-validate, accept per field, and mark what is still uncertain for review. The W2D8 and W2D9 baselines showed the strong tier, given the same OCR text and prompt, makes exactly the cheap tier's mistakes (the two OCR-garbled seller GSTINs). Escalation has to give it something new.

**Choice.**
1. **What escalates** (`cascade.escalation_notes`): every field touched by a failed validator, plus every field with confidence strictly below the threshold. A cross-field validator lists every field it checked (`grand_total`: taxable, the three taxes and grand total; `tax_consistency`: both GSTINs and the taxes; `line_items_total`: line items and taxable total), so its failure escalates the whole set. That set is the cross-check set.
2. **What the strong tier is told** (prompt `extract-v1-escalate`): the OCR text plus, per flagged field, what the cheap tier read and why the field was flagged (the validator's message, "value not found in the OCR text", "two readings disagreed"). Unlike `extract-v1`, the prompt does not say to copy GSTINs exactly even if they look wrong. It describes the GSTIN pattern and common OCR look-alikes, and says a flag means something may be wrong, not what is right. The notes are stored in the strong attempt's `raw_output.notes`.
3. **How fields are accepted** (`cascade.route`): escalated fields take the strong value; the merged result is validated again. Escalated fields are re-scored on it with model_signal 0.5 (the strong tier answers once; decision 006); cheap fields keep their score. A field `needs_review` if its confidence is below the threshold or a validator touching it still fails on the merged result. The document becomes `needs_review` if any field does, else `done`.
4. **Job shape.** The cascade is a third committed step after `extracted`. It rebuilds the cheap extraction, confidences and signals from the stored attempt (signals are kept in `raw_output.signals`) rather than memory, so a retry sees what the first try saw. The strong attempt, `final_fields` and the status change commit together: a worker killed during the strong call leaves the document `extracted` with no strong attempt and no final fields, and the retry redoes only the strong call.

**Why.** Telling the strong tier the reason is the only lever left that doesn't change the evidence (better OCR or page images would). Whether it works is an eval question for W2D11; this record doesn't assume it does.

**Consequences of the current weights (0.5 / 0.3 / 0.2) at threshold 0.8.**
- A field that passes validation and is found in the OCR, but whose two cheap samples disagree, scores exactly 0.8. That is not below 0.8, so **sample disagreement alone never escalates at the default threshold**. It matters only together with another failing signal, or at a higher threshold.
- A field that passes validation but isn't found in the OCR scores at most 0.7 and always escalates. After the strong tier it can reach at most 0.6 (0.5 + 0 + 0.1), so it always ends in review. Unprinted zero taxes are exempt (decision 006); other values the OCR mangles but the model reads right (run 13: one GSTIN, three invoices' line items) will cost a strong call and a review.
- Strong-tier fields max out at 0.9, so at threshold 0.9 or above every escalated field ends in review.

These are what the W2D11 threshold sweep and the W3 calibration table should test, not reasons to retune now.
