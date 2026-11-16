import json
import random
from pathlib import Path

from eval.generator.dataset import write_ground_truth
from eval.generator.invoice import build_invoice
from hisaab_schemas import InvoiceExtraction


def test_ground_truth_round_trips_exactly(tmp_path: Path) -> None:
    inv = build_invoice(random.Random(9))
    path = tmp_path / "0001.json"
    write_ground_truth(inv, path)

    raw = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(raw["grand_total"], str)  # never a float
    assert raw["invoice_date"] == inv.truth.invoice_date.isoformat()
    assert InvoiceExtraction.model_validate_json(path.read_text(encoding="utf-8")) == inv.truth
