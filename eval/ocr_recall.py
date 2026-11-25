"""OCR recall: does each true value appear in the OCR text at all? No model calls, so it's free.

If OCR never captured a value, no extraction model can get it right, so this measures the
ceiling OCR puts on every config. Values and OCR text are compared with punctuation, spaces and
case removed, so `4,35,451.10`, `435451.10` and `4 35 451,10` all match.

    python -m eval.ocr_recall                     # default OCR (table-line removal)
    python -m eval.ocr_recall --preprocess none   # raw Tesseract, for comparison

Needs Tesseract, so run it in the eval container:
    docker compose run --rm eval python -m eval.ocr_recall
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from hisaab_schemas import InvoiceExtraction
from hisaab_worker.ocr import TesseractEngine
from hisaab_worker.pages import render_pages

DATASETS = Path(__file__).resolve().parent / "datasets"
GROUPS = ("header", "gstin", "totals", "line_items", "rows")
DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d %b %Y")  # every format the generator prints
SYNTHETIC_SETS = (
    "synthetic-v1",
    "synthetic-heldout",
    "synthetic-scan",
    "synthetic-heavy",
    "synthetic-scan-heldout",
    "synthetic-heavy-heldout",
)


def canon(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.casefold())


Value = str | tuple[str, ...]  # a tuple is alternatives: any one appearing counts as found


class Row(tuple):
    """Parts of one table row that must all appear on the same OCR line (reading order)."""


def synthetic_values(truth: InvoiceExtraction) -> dict[str, list[Value]]:
    taxes = [f"{v:.2f}" for v in (truth.cgst, truth.sgst, truth.igst) if v]
    printed_dates = tuple(truth.invoice_date.strftime(f) for f in DATE_FORMATS)
    return {
        "header": [truth.invoice_number, printed_dates, truth.seller_name, truth.buyer_name],
        "gstin": [truth.seller_gstin, truth.buyer_gstin],
        "totals": [f"{truth.taxable_total:.2f}", *taxes, f"{truth.grand_total:.2f}"],
        "line_items": [f"{i.taxable_value:.2f}" for i in truth.line_items],
        "rows": [
            Row((i.description, str(i.quantity), f"{i.taxable_value:.2f}"))
            for i in truth.line_items
        ],
    }


def external_values(ann: dict) -> dict[str, list[Value]]:
    inv, sub = ann["invoice"], ann["subtotal"]
    return {
        "header": [
            inv["invoice_number"],
            inv["invoice_date"],
            inv["seller_name"],
            inv["client_name"],
        ],
        "gstin": [],
        "totals": [v for v in (sub.get("tax"), sub.get("total")) if v],
        "line_items": [i["total_price"] for i in ann["items"] if i.get("total_price")],
        "rows": [
            Row((i["description"].splitlines()[0], i["total_price"]))
            for i in ann["items"]
            if i.get("total_price") and i.get("description")
        ],
    }


def documents():
    """(set name, page images, expected values) for every labeled document."""
    for name in SYNTHETIC_SETS:
        folder = DATASETS / name
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        for doc in manifest["documents"]:
            truth = InvoiceExtraction.model_validate_json(
                (folder / f"{doc['id']}.json").read_text(encoding="utf-8")
            )
            pages = render_pages((folder / f"{doc['id']}.pdf").read_bytes(), "application/pdf")
            yield f"{name}/{doc['layout']}", pages, synthetic_values(truth)
    for img in sorted((DATASETS / "external" / "kaggle-invoices").glob("*.jpg")):
        ann = json.loads(img.with_suffix(".json").read_text(encoding="utf-8"))
        pages = render_pages(img.read_bytes(), "image/jpeg")
        yield "external/kaggle", pages, external_values(ann)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.ocr_recall")
    parser.add_argument("--preprocess", default="lines", help="lines (default) | none")
    parser.add_argument("--psm", type=int, default=4, help="Tesseract page segmentation mode")
    args = parser.parse_args()
    engine = TesseractEngine(preprocess=args.preprocess, psm=args.psm)
    found: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for set_name, pages, values in documents():
        raw = "\n".join(engine.read(page)[0] for page in pages)
        text = canon(raw)
        lines = [canon(line) for line in raw.splitlines()]
        for group, vals in values.items():
            for v in vals:
                if isinstance(v, Row):
                    hit = any(all(canon(p) in line for p in v) for line in lines)
                else:
                    options = v if isinstance(v, tuple) else (v,)
                    hit = any(o and canon(o) in text for o in options)
                found[(set_name, group)][0] += hit
                found[(set_name, group)][1] += 1

    print(f"OCR recall · engine {engine.name}")
    print(f"| Set | {' | '.join(GROUPS)} | all |")
    print(f"| --- |{' --- |' * (len(GROUPS) + 1)}")
    for set_name in sorted({s for s, _ in found}):
        cells, hits, total = [], 0, 0
        for group in GROUPS:
            h, n = found[(set_name, group)]
            cells.append(f"{h}/{n} ({100 * h / n:.0f}%)" if n else "–")
            hits, total = hits + h, total + n
        print(f"| {set_name} | {' | '.join(cells)} | {100 * hits / total:.1f}% |")


if __name__ == "__main__":
    main()
