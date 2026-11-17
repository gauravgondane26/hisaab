# External sample: High-Quality Invoice Images for OCR (8 images)

- **Source:** Kaggle, "High-Quality Invoice Images for OCR" by Osama Hosam Abdellatif
  (https://www.kaggle.com/datasets/osamahosamabdellatif/high-quality-invoice-images-for-ocr),
  via the Hugging Face mirror `Shubhal829/high-quality-invoice-images-for-ocr`.
- **License:** Open Database License (ODbL) for the database, Database Contents License (DbCL)
  for the contents, as reported by Kaggle's API on 2026-11-17. Redistributed here unmodified,
  with this attribution.
- **What it is:** synthetic US/EU-style invoices (fictional names and addresses, VAT, `$`). Not
  Indian GST invoices, so they are not scored as GST extraction. They are used only to check
  that OCR changes (e.g. table-line removal) generalize to table styles we didn't design.
- **Files:** `<name>.jpg` is the image; `<name>.json` is the dataset's own annotation, unmodified.
- **Selection:** 8 of the 1,414 annotated samples (all annotated samples are in `batch1`):
  the first 4 and 4 spread through the batch. Unannotated batches 2 and 3 were left out; a
  spot check showed what look like real company names and email addresses.
