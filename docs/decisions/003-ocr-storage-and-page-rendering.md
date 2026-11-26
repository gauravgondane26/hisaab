# 003: OCR output lives in object storage; pages render with pypdfium2

**Context.** W1D5 needs page images for the review UI and OCR text plus word boxes for extraction and bounding-box matching. PLAN.md section 8 has no table for OCR output, and the roadmap suggested poppler for PDF rendering.

**Choice.**
- Pages render at 300 DPI with `pypdfium2` (a pip wheel bundling PDFium) and are stored as `documents/<id>/pages/<n>.png`.
- OCR output is one JSON object per document, `documents/<id>/ocr.json`, shaped by `hisaab_schemas.ocr.OCRResult` (per page: size, image key, text, words with pixel boxes and confidence). No new table.
- The worker depends on `hisaab-api` and reuses its models, DB session, storage and settings rather than duplicating them in a new package.
- A job locks its document row (`SELECT … FOR UPDATE SKIP LOCKED`) for its whole run (since W2D10, for each step: every step commits and the next one locks the row again). A duplicate job running at the same time is a no-op. Work already done is detected from `documents.status`.

**Why.** pypdfium2 needs no system packages and works on Windows, Linux and in CI, while poppler would be one more apt/winget dependency. OCR output is written once, read whole, and never queried by column, so a blob fits better than rows. Deterministic object keys mean a job killed mid-run simply overwrites on retry. The `(document_id, tier)` unique constraint guards attempt rows from W1D6 on.
