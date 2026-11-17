"""Write generated invoices to disk: NNNN.pdf beside NNNN.json (ground truth)."""

import json
import random
from pathlib import Path

from eval.generator.invoice import GeneratedInvoice, build_invoice
from eval.generator.render import LAYOUTS, bordered_style, render_pdf


def write_ground_truth(inv: GeneratedInvoice, path: Path) -> None:
    # Pydantic writes Decimals as strings, so amounts survive the round trip exactly.
    path.write_text(inv.truth.model_dump_json(indent=2) + "\n", encoding="utf-8")


def generate_dataset(seed: int, count: int, out: Path, layouts: tuple[str, ...] = LAYOUTS) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for stale in [*out.glob("[0-9][0-9][0-9][0-9].pdf"), *out.glob("[0-9][0-9][0-9][0-9].json")]:
        stale.unlink()

    documents = []
    for i in range(1, count + 1):
        # One RNG per document, so document i is the same whatever the count.
        inv = build_invoice(random.Random(f"{seed}:{i}"))
        layout = layouts[(i - 1) % len(layouts)]
        # Style gets its own RNG so adding it never changes the invoice data for a seed.
        style = bordered_style(random.Random(f"{seed}:{i}:style")) if layout == "bordered" else None
        stem = f"{i:04d}"
        (out / f"{stem}.pdf").write_bytes(render_pdf(inv, layout, style))
        write_ground_truth(inv, out / f"{stem}.json")
        documents.append({"id": stem, "layout": layout, **({"style": style} if style else {})})

    manifest = {"seed": seed, "count": count, "documents": documents}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
