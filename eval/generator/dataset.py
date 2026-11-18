"""Write generated invoices to disk: NNNN.pdf beside NNNN.json (ground truth)."""

import json
import random
from pathlib import Path

from eval.generator.invoice import GeneratedInvoice, build_invoice
from eval.generator.noise import degrade, noise_params
from eval.generator.render import LAYOUTS, bordered_style, render_pdf


def write_ground_truth(inv: GeneratedInvoice, path: Path) -> None:
    # Pydantic writes Decimals as strings, so amounts survive the round trip exactly.
    path.write_text(inv.truth.model_dump_json(indent=2) + "\n", encoding="utf-8")


def generate_dataset(
    seed: int,
    count: int,
    out: Path,
    layouts: tuple[str, ...] = LAYOUTS,
    noise: str | None = None,
) -> None:
    """With `noise` (a level in noise.LEVELS), each PDF is degraded to look scanned; the
    ground truth is unchanged, so a noisy document is scored against the clean values."""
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
        pdf = render_pdf(inv, layout, style)
        entry = {"id": stem, "layout": layout, **({"style": style} if style else {})}
        if noise:
            # Noise gets its own RNG too, so the same seed gives the same invoices clean or noisy.
            params = noise_params(random.Random(f"{seed}:{i}:noise"), noise)
            pdf = degrade(pdf, params)
            entry["noise"] = params
        (out / f"{stem}.pdf").write_bytes(pdf)
        write_ground_truth(inv, out / f"{stem}.json")
        documents.append(entry)

    manifest = {"seed": seed, "count": count, **({"noise": noise} if noise else {})}
    manifest["documents"] = documents
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
