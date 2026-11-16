"""Write generated invoices to disk: NNNN.pdf beside NNNN.json (ground truth)."""

from pathlib import Path

from eval.generator.invoice import GeneratedInvoice


def write_ground_truth(inv: GeneratedInvoice, path: Path) -> None:
    # Pydantic writes Decimals as strings, so amounts survive the round trip exactly.
    path.write_text(inv.truth.model_dump_json(indent=2) + "\n", encoding="utf-8")
