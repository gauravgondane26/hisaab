"""Summarize an eval run as markdown: per-field accuracy, document accuracy, cost."""

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.models import EvalResult, EvalRun
from hisaab_schemas import SCALAR_FIELDS

CHECKS = ("line_item_count", "line_items_sum")


def report(session: Session, run_id: int) -> str:
    run = session.get(EvalRun, run_id)
    if run is None:
        raise ValueError(f"no eval run {run_id}")
    rows = session.scalars(select(EvalResult).where(EvalResult.run_id == run_id)).all()

    by_field: dict[str, list[bool]] = defaultdict(list)
    by_doc: dict[object, list[bool]] = defaultdict(list)
    for r in rows:
        by_field[r.field_name].append(r.correct)
        if r.field_name in SCALAR_FIELDS:
            by_doc[r.document_id].append(r.correct)

    def pct(hits: list[bool]) -> str:
        return f"{sum(hits)}/{len(hits)} ({100 * sum(hits) / len(hits):.1f}%)" if hits else "n/a"

    scalar_hits = [c for f in SCALAR_FIELDS for c in by_field[f]]
    docs_all_correct = [all(v) for v in by_doc.values()]
    per_doc = run.total_cost_usd / run.document_count if run.document_count else Decimal(0)

    lines = [
        f"**Run {run.id}** · config `{run.config_name}` · git `{run.git_sha[:12]}` · "
        f"{run.created_at:%Y-%m-%d %H:%M} UTC · OCR `{run.config.get('ocr_engine', 'unrecorded')}`",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Documents | {run.document_count} |",
        f"| Scalar field accuracy | {pct(scalar_hits)} |",
        f"| Document accuracy (all 11 scalar fields correct) | {pct(docs_all_correct)} |",
        f"| Line item count correct | {pct(by_field['line_item_count'])} |",
        f"| Line items sum to taxable total (±1.00) | {pct(by_field['line_items_sum'])} |",
        f"| Total cost | ${run.total_cost_usd:.6f} |",
        f"| Cost per document | ${per_doc:.6f} |",
        "",
        "| Field | Correct | Accuracy |",
        "| --- | --- | --- |",
    ]
    for field in SCALAR_FIELDS:
        hits = by_field[field]
        acc = f"{100 * sum(hits) / len(hits):.1f}%" if hits else "n/a"
        lines.append(f"| `{field}` | {sum(hits)}/{len(hits)} | {acc} |")
    return "\n".join(lines)
