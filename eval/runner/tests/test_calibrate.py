from decimal import Decimal
from types import SimpleNamespace

from eval.calibrate import rescore


def row(validator: str, ocr: str, model: str, correct: bool = True):
    signals = {"validator": validator, "ocr": ocr, "model": model}
    return SimpleNamespace(field_name="seller_name", correct=correct, signals=signals)


def test_rescore_applies_new_weights_and_one_sample() -> None:
    rows = [row("1", "0.9", "1"), row("1", "0", "0"), SimpleNamespace(signals=None)]
    weights = (Decimal("0.5"), Decimal("0.3"), Decimal("0.2"))
    assert [r.confidence for r in rescore(rows, weights, False)] == [
        Decimal("0.9700"),
        Decimal("0.5000"),
    ]
    assert [r.confidence for r in rescore(rows, weights, True)] == [
        Decimal("0.8700"),
        Decimal("0.6000"),
    ]
    shifted = (Decimal("0.7"), Decimal("0.2"), Decimal("0.1"))
    assert rescore(rows, shifted, False)[1].confidence == Decimal("0.7000")
