# 020: Input limits and edge cases

## Context

Uploads were capped at 10 MB (413, `MAX_UPLOAD_BYTES`) and typed by magic bytes (PDF, PNG,
JPEG), but the worker rendered every page of a PDF at 300 DPI into one list before OCR: about
26 MB per A4 page, so a 40-page PDF, or one poster-sized page, would pass the worker's 1 GiB
Kubernetes limit. An out-of-memory kill looks like a dead worker, so the job is requeued twice
(decision 017) and then sits in RQ's failed registry with the document stuck. Photos had two
quieter problems: EXIF rotation was ignored (a sideways phone photo was OCR'd sideways), and
transparent PNGs turned transparent pixels black. A blank upload still cost a model call.

## Choices

- **Render one page at a time.** `render_pages` yields pages, so OCR holds one page in memory.
- **At most 10 pages** (`pages.MAX_PAGES`). Invoices run to a few pages; more is unlikely to be
  an invoice and costs OCR time and prompt tokens. Checked before rendering; the document fails
  at `ocr` with `UnusableDocument: the PDF has N pages; the limit is 10`.
- **At most about 20 MP per page** (`pages.MAX_PAGE_PIXELS`, roughly A3 at 300 DPI). Bigger PDF
  pages render at a lower DPI and bigger images are scaled down (a JPEG decodes at a fraction of
  its size via `draft`); A4, Letter and Legal still render at 300 DPI, so eval OCR is unchanged.
  pdfium rounds each side up, so a capped page can land a few pixels over. Images beyond PIL's
  decompression-bomb limit (about 179 MP) fail with PIL's error.
- **Photos upright and on white.** `ImageOps.exif_transpose` applies the camera's rotation, and
  transparency is flattened onto white before OCR. With real Tesseract, a sideways JPEG of
  synthetic invoice 0002 read its invoice number only with the rotation applied.
- **No text, no model call.** If OCR finds no text on any page, the document fails at `ocr`
  (`UnusableDocument: no text found on any page (blank, or too faint to read)`) after the pages
  and `ocr.json` are stored, so the viewer shows what was uploaded. Blank pages inside a longer
  document are kept as they are.
- A PDF with no pages doesn't open in pdfium and fails at `ocr` like any corrupt PDF.

## Limits

- The limits are constants in `hisaab_worker.pages`, not settings; change them there.
- No eval dataset is affected: eval seeds PDFs only (A4, rendered as before), and the Kaggle
  JPEGs used by `eval.ocr_recall` have no EXIF rotation and are under 4 MP.
