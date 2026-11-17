import json
import random
from pathlib import Path

import pytest

from eval.generator.invoice import build_invoice
from hisaab_schemas import InvoiceExtraction

DATASETS = Path(__file__).resolve().parents[2] / "datasets"


@pytest.mark.parametrize(("dataset", "count"), [("synthetic-v1", 20), ("synthetic-heldout", 12)])
def test_committed_ground_truth_matches_its_seed(dataset: str, count: int) -> None:
    """Runs anywhere: ground truth does not depend on WeasyPrint or fonts."""
    folder = DATASETS / dataset
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["documents"]) == manifest["count"] == count
    for i, doc in enumerate(manifest["documents"], start=1):
        expected = build_invoice(random.Random(f"{manifest['seed']}:{i}")).truth
        actual = (folder / f"{doc['id']}.json").read_text(encoding="utf-8")
        assert InvoiceExtraction.model_validate_json(actual) == expected


def test_same_seed_regenerates_identical_files(tmp_path: Path) -> None:
    try:
        import weasyprint  # noqa: F401
    except OSError:
        pytest.skip("WeasyPrint system libraries not available")
    from eval.generator.dataset import generate_dataset

    generate_dataset(42, 6, tmp_path / "a")
    generate_dataset(42, 6, tmp_path / "b")
    names = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert len(names) == 13  # 6 PDFs + 6 JSONs + manifest
    for name in names:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name
