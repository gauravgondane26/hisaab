"""Re-score an eval run's stored confidence signals under other settings, for free.

    python -m eval.calibrate --run-id 27 [--weights 0.6,0.3,0.1] [--one-sample]

Prints the calibration table the run would have had: same values and correctness, only the
confidence recomputed from each field's stored signals (runs from W3D20 on). `--one-sample`
sets every model signal to 0.5, as if the cheap tier had been asked once (decision 006).
"""

import argparse
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.db import get_engine
from hisaab_api.eval_runs import calibration
from hisaab_api.models import EvalResult
from hisaab_worker.confidence import ConfidenceConfig, Signals


def rescore(rows, weights: tuple[Decimal, Decimal, Decimal], one_sample: bool) -> list:
    config = ConfidenceConfig(*weights, samples={})  # the pipeline's own formula and rounding
    out = []
    for r in rows:
        if r.signals is None:
            continue
        model = Decimal("0.5") if one_sample else Decimal(r.signals["model"])
        sigs = Signals(Decimal(r.signals["validator"]), Decimal(r.signals["ocr"]), model)
        out.append(
            SimpleNamespace(
                field_name=r.field_name, correct=r.correct, confidence=sigs.total(config)
            )
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.calibrate")
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--weights", default="0.5,0.3,0.2", help="validator,ocr,model")
    parser.add_argument("--one-sample", action="store_true")
    args = parser.parse_args()
    weights = tuple(Decimal(w) for w in args.weights.split(","))
    if len(weights) != 3 or sum(weights) != 1:
        parser.error("--weights needs three numbers summing to 1")
    with Session(get_engine()) as session:
        rows = session.scalars(select(EvalResult).where(EvalResult.run_id == args.run_id)).all()
    scored = rescore(rows, weights, args.one_sample)
    if not scored:
        raise SystemExit(f"run {args.run_id} has no stored signals (runs before W3D20 don't)")
    print("| Confidence | Fields | Accuracy |\n| --- | --- | --- |")
    for b in calibration(scored):
        n = b.correct.total
        acc = f"{b.correct.hits}/{n} ({100 * b.correct.hits / n:.1f}%)" if n else "n/a"
        print(f"| [{b.low}, {b.high}{']' if b.high == 1 else ')'} | {n} | {acc} |")


if __name__ == "__main__":
    main()
