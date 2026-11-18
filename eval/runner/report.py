"""Summarize an eval run as markdown: per-field accuracy, document accuracy, cost."""

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.models import EvalResult, EvalRun
from hisaab_schemas import SCALAR_FIELDS

CHECKS = ("line_item_count", "line_items_sum")
ROUTED_CHECKS = (*SCALAR_FIELDS, "line_item_count")  # one row per routed field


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
        f"**Run {run.id}** · config `{run.config_name}` · dataset `{run.config['dataset']}` · "
        f"git `{run.git_sha[:12]}` · "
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
    ]
    if run.cost_by_tier:
        split = ", ".join(f"{tier} ${Decimal(c):.6f}" for tier, c in run.cost_by_tier.items())
        lines.append(f"| Cost by tier | {split} |")
    lines += _routing(rows)
    lines += [
        "",
        "| Field | Correct | Accuracy |",
        "| --- | --- | --- |",
    ]
    for field in SCALAR_FIELDS:
        hits = by_field[field]
        acc = f"{100 * sum(hits) / len(hits):.1f}%" if hits else "n/a"
        lines.append(f"| `{field}` | {sum(hits)}/{len(hits)} | {acc} |")
    return "\n".join(lines)


def _routing(rows: list[EvalResult]) -> list[str]:
    """Cascade-only rows: escalation and review rates, and errors nothing flagged.

    Rates are over routed fields: the 11 scalars plus line items (scored once, via the
    line_item_count check), so 12 per document.
    """
    routed = [r for r in rows if r.needs_review is not None and r.field_name in ROUTED_CHECKS]
    if not routed:
        return []

    def share(hits: list[bool]) -> str:
        return f"{sum(hits)}/{len(hits)} ({100 * sum(hits) / len(hits):.1f}%)"

    docs_escalated: dict[object, bool] = defaultdict(bool)
    docs_review: dict[object, bool] = defaultdict(bool)
    for r in routed:
        docs_escalated[r.document_id] |= r.tier_used == "strong"
        docs_review[r.document_id] |= r.needs_review
    return [
        f"| Escalation rate (fields sent to the strong tier) | "
        f"{share([r.tier_used == 'strong' for r in routed])} |",
        f"| Documents with any escalation | {share(list(docs_escalated.values()))} |",
        f"| Human review rate (fields) | {share([r.needs_review for r in routed])} |",
        f"| Documents needing review | {share(list(docs_review.values()))} |",
        f"| Wrong and not flagged for review | "
        f"{sum(not r.correct and not r.needs_review for r in routed)} |",
    ]
