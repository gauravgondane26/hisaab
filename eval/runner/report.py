"""Render an eval run's summary as markdown: per-field accuracy, document accuracy, cost.

The numbers come from `hisaab_api.eval_runs.summarize`, the same summary `GET /eval/runs/{id}`
returns, so the report and the API can't disagree.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.eval_runs import summarize
from hisaab_api.models import EvalResult, EvalRun
from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.api import Ratio


def report(session: Session, run_id: int) -> str:
    run = session.get(EvalRun, run_id)
    if run is None:
        raise ValueError(f"no eval run {run_id}")
    rows = session.scalars(select(EvalResult).where(EvalResult.run_id == run_id)).all()
    s = summarize(run, rows)
    fields = {f.field_name: f.correct for f in s.fields}

    # A queued run's git sha is the one `make up` set, not necessarily the code that ran.
    queued = (
        " · queued (git from `make up`; don't cite)" if s.config.get("trigger") == "queued" else ""
    )
    lines = [
        f"**Run {s.id}** · config `{s.config_name}` · dataset `{s.dataset}` · "
        f"git `{s.git_sha[:12]}` · "
        f"{s.created_at:%Y-%m-%d %H:%M} UTC · OCR `{s.config.get('ocr_engine', 'unrecorded')}`"
        f"{queued}",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Documents | {s.document_count} |",
        f"| Scalar field accuracy | {_pct(s.scalar_accuracy)} |",
        f"| Document accuracy (all 11 scalar fields correct) | {_pct(s.document_accuracy)} |",
        f"| Line item count correct | {_pct(fields.get('line_item_count'))} |",
        f"| Line items sum to taxable total (±1.00) | {_pct(fields.get('line_items_sum'))} |",
        f"| Total cost | ${s.total_cost_usd:.6f} |",
        f"| Cost per document | ${s.cost_per_document_usd:.6f} |",
    ]
    if s.cost_by_tier:
        split = ", ".join(f"{tier} ${cost:.6f}" for tier, cost in s.cost_by_tier.items())
        lines.append(f"| Cost by tier | {split} |")
    if s.routing:
        r = s.routing
        lines += [
            f"| Escalation rate (fields sent to the strong tier) | {_pct(r.escalated_fields)} |",
            f"| Documents with any escalation | {_pct(r.escalated_documents)} |",
            f"| Human review rate (fields) | {_pct(r.review_fields)} |",
            f"| Documents needing review | {_pct(r.review_documents)} |",
            f"| Wrong and not flagged for review | {r.wrong_unflagged} |",
        ]
    routed = {f.field_name: f for f in s.fields if f.escalated is not None}
    extra = " Escalated | Review | Wrong, unflagged |" if routed else ""
    lines += [
        "",
        f"| Field | Correct | Accuracy |{extra}",
        "| --- | --- | --- |" + (" --- | --- | --- |" if routed else ""),
    ]
    for field in SCALAR_FIELDS:
        ratio = fields.get(field, Ratio(hits=0, total=0))
        acc = f"{100 * ratio.hits / ratio.total:.1f}%" if ratio.total else "n/a"
        row = f"| `{field}` | {ratio.hits}/{ratio.total} | {acc} |"
        if f := routed.get(field):
            row += f" {f.escalated} | {f.needs_review} | {f.wrong_unflagged} |"
        lines.append(row)
    if any(b.correct.total for b in s.calibration):
        lines += [
            "",
            "Calibration (routed fields; line items count once):",
            "",
            "| Confidence | Fields | Accuracy |",
            "| --- | --- | --- |",
        ]
        for b in s.calibration:
            top = "]" if b.high == 1 else ")"
            lines.append(f"| [{b.low}, {b.high}{top} | {b.correct.total} | {_pct(b.correct)} |")
    return "\n".join(lines)


def _pct(ratio: Ratio | None) -> str:
    if not ratio or not ratio.total:
        return "n/a"
    return f"{ratio.hits}/{ratio.total} ({100 * ratio.hits / ratio.total:.1f}%)"
