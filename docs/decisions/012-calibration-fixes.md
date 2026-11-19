# 012: Calibration fixes: missing values fail, OCR confidence counts, one cheap sample

**Context.** W3D19's calibration table showed that on badly scanned invoices the cheap tier's confidence lied in the middle of its scale. Fields scored 0.7–0.8 were right only 16% of the time on `synthetic-heavy`, and on a fresh set (`synthetic-heavy-heldout`, run 26) **0 of 63**. Confidence wasn't even monotonic. A score of 0.7 is exactly "every validator passed, both samples agree, value not in the OCR": a missing value passes every validator that applies to it. Decision 010 folded three proposed fixes into W3D20: 4a (nulls fail), 4b (Tesseract word confidence) and 4d (one cheap sample). They were to be measured on `synthetic-v1` plus fresh noisy held-out sets, never tuned on `synthetic-scan`/`synthetic-heavy`.

**Choice** (all in `config/confidence.yaml` and `hisaab_worker.confidence`):
1. **Missing expected fields fail their check.** A null in `expected_fields` gets validator signal 0. The list is `seller_name`, `buyer_name`, `buyer_gstin`, `taxable_total` (4a as proposed) plus `cgst`, `sgst`, `igst`. The prompt asks for "0" when a tax isn't charged, so a null tax means it wasn't read. The validators' four required fields already failed when missing.
2. **The OCR signal is graded.** It is the mean Tesseract confidence of the words the value matched, from 0 to 1, instead of found / not found. Bounding boxes now carry `conf`. An unprinted zero tax still counts as found.
3. **The cheap tier asks once** (`samples.cheap: 1`, model signal 0.5).
4. **Weights stay 0.5 / 0.3 / 0.2.** PLAN.md section 10's default remedy, shifting weight toward validators, makes bad scans worse: validators are what lift the wrong values. At 0.7/0.2/0.1, the 0.8–0.9 bucket on `synthetic-heavy-heldout` is 5/47 correct.
5. **Every eval result stores its three signals** (`eval_results.signals`, migration 0007). `python -m eval.calibrate --run-id N [--weights v,o,m] [--one-sample]` re-scores a run offline, so these choices cost no model calls.

**Evidence.** Cheap-only, correct / fields per confidence bucket. Before: runs 24–26 at `01064da`. After fixes 1–2 (two samples, taxes not yet expected): runs 27–29 at `ff085f6`. Final settings: an exact offline re-score of runs 27–29, because only the validator signal of null taxes and the model signal change.

| Bucket | v1 before | v1 final | scan-heldout before | scan-heldout final | heavy-heldout before | heavy-heldout final |
| --- | --- | --- | --- | --- | --- | --- |
| below 0.5 | 0/1 | 1/4 | 1/12 | 11/27 | 1/48 | 13/138 |
| 0.5–0.6 | 2/4 | none | 12/18 | none | 13/38 | none |
| 0.6–0.7 | none | none | none | 7/11 | none | 5/18 |
| 0.7–0.8 | 3/3 | 6/6 | 2/6 | 6/6 | **0/63** | 1/10 |
| 0.8–0.9 | none | 172/172 | 0/1 | 159/159 | 2/8 | **51/57** |
| 0.9–1.0 | 232/232 | 47/47 | 201/203 | 34/37 | 70/83 | 15/17 |

- **At 0.8 and above**, the final settings are 100% correct on clean invoices (219/219), 98.4% on ordinary scans (193/196) and 89% on bad scans (66/74). Before, the top bucket on bad scans was 84%, with 63 confidently wrong fields just below it.
- **Below 0.8 on bad scans**, only 19/166 are correct, so the fields that need a second look now score low.
- **The second cheap sample doesn't earn its cost.** On a 0.7 threshold it catches no extra wrong values on `synthetic-v1` or `synthetic-scan-heldout`, and 5 of 155 on `synthetic-heavy-heldout`, adding 3 false alarms, while doubling the cheap tier's cost.

**Consequences.**
- With one sample, an agreeing field tops out near 0.9 (0.5 + 0.3 × OCR confidence + 0.1), so the trust line moves from about 0.9 to 0.8. The cascade thresholds (0.6–0.9) mean something different now; the Gate 1 re-run (W3D21) re-measures them.
- The cheap tier costs about half as much per document.

**Caveats.**
- The tax gap (taxes missing from the expected list) was found by inspecting `synthetic-heavy-heldout`. The rule follows from the prompt, not from fitting numbers, but that set is no longer untouched for this one change.
- The final-settings column is derived offline from stored signals; the Gate 1 re-run confirms it with real model calls.
- Small buckets on clean data (4 to 11 fields) say little either way.
