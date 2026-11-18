"""Eval runs over HTTP (PLAN.md section 9), and the run summary the markdown report renders."""

from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from rq import Queue
from rq.job import Job, JobStatus
from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.db import get_session
from hisaab_api.models import EvalResult, EvalRun
from hisaab_api.queue import enqueue_eval, get_eval_queue
from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.api import (
    EvalJobOut,
    EvalRunDetail,
    EvalRunIn,
    EvalRunSummary,
    FieldResult,
    Ratio,
    Routing,
)

router = APIRouter(prefix="/eval", tags=["eval"])

CHECKS = (*SCALAR_FIELDS, "line_item_count", "line_items_sum")  # every scored check, in order
ROUTED_CHECKS = (*SCALAR_FIELDS, "line_item_count")  # one per routed field
MICRO_USD = Decimal("0.000001")


def summarize(run: EvalRun, rows: Sequence[EvalResult]) -> EvalRunDetail:
    """Accuracy, cost and routing rates of one run, computed from its results."""
    by_field: dict[str, list[bool]] = defaultdict(list)
    by_doc: dict[object, list[bool]] = defaultdict(list)
    for r in rows:
        by_field[r.field_name].append(r.correct)
        if r.field_name in SCALAR_FIELDS:
            by_doc[r.document_id].append(r.correct)
    per_doc = run.total_cost_usd / run.document_count if run.document_count else Decimal(0)
    return EvalRunDetail(
        id=run.id,
        config_name=run.config_name,
        dataset=run.config["dataset"],
        git_sha=run.git_sha,
        created_at=run.created_at,
        document_count=run.document_count,
        total_cost_usd=run.total_cost_usd,
        cost_per_document_usd=per_doc.quantize(MICRO_USD),
        scalar_accuracy=_ratio([c for f in SCALAR_FIELDS for c in by_field.get(f, [])]),
        document_accuracy=_ratio([all(v) for v in by_doc.values()]),
        config=run.config,
        cost_by_tier=run.cost_by_tier,
        routing=_routing(rows),
        fields=[
            FieldResult(field_name=f, correct=_ratio(by_field[f])) for f in CHECKS if f in by_field
        ],
    )


def _ratio(hits: list[bool]) -> Ratio:
    return Ratio(hits=sum(hits), total=len(hits))


def _routing(rows: Sequence[EvalResult]) -> Routing | None:
    """Cascade runs record `needs_review` on every result; single-tier runs leave it null."""
    routed = [r for r in rows if r.needs_review is not None and r.field_name in ROUTED_CHECKS]
    if not routed:
        return None
    docs_escalated: dict[object, bool] = defaultdict(bool)
    docs_review: dict[object, bool] = defaultdict(bool)
    for r in routed:
        docs_escalated[r.document_id] |= r.tier_used == "strong"
        docs_review[r.document_id] |= r.needs_review
    return Routing(
        escalated_fields=_ratio([r.tier_used == "strong" for r in routed]),
        escalated_documents=_ratio(list(docs_escalated.values())),
        review_fields=_ratio([r.needs_review for r in routed]),
        review_documents=_ratio(list(docs_review.values())),
        wrong_unflagged=sum(not r.correct and not r.needs_review for r in routed),
    )


@router.get("/runs", response_model=list[EvalRunSummary])
def list_runs(
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[EvalRunSummary]:
    """Newest first."""
    runs = session.scalars(select(EvalRun).order_by(EvalRun.id.desc()).limit(limit)).all()
    results: dict[int, list[EvalResult]] = defaultdict(list)
    for r in session.scalars(
        select(EvalResult).where(EvalResult.run_id.in_([run.id for run in runs]))
    ):
        results[r.run_id].append(r)
    return [summarize(run, results[run.id]) for run in runs]


@router.get("/runs/{run_id}", response_model=EvalRunDetail)
def get_run(run_id: int, session: Annotated[Session, Depends(get_session)]) -> EvalRunDetail:
    run = session.get(EvalRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "eval run not found")
    rows = session.scalars(select(EvalResult).where(EvalResult.run_id == run.id)).all()
    return summarize(run, rows)


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED, response_model=EvalJobOut)
def start_run(body: EvalRunIn, queue: Annotated[Queue, Depends(get_eval_queue)]) -> EvalJobOut:
    """Queue an eval run for the eval worker (it spends model money, within the daily cap).
    Poll `GET /eval/jobs/{id}`: once finished it names the new run."""
    return _job_out(enqueue_eval(queue, body.config_name, body.dataset))


@router.get("/jobs/{job_id}", response_model=EvalJobOut)
def get_job(job_id: str, queue: Annotated[Queue, Depends(get_eval_queue)]) -> EvalJobOut:
    job = queue.fetch_job(job_id)  # None for unknown ids and for other queues' jobs
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "eval job not found")
    return _job_out(job)


def _job_out(job: Job) -> EvalJobOut:
    state = job.get_status()
    result = job.latest_result()
    error = None
    if state == JobStatus.FAILED and result is not None and result.exc_string:
        error = result.exc_string.strip().splitlines()[-1]
    config_name, dataset = job.args
    return EvalJobOut(
        id=job.id,
        status=state.value,
        config_name=config_name,
        dataset=dataset,
        run_id=job.return_value() if state == JobStatus.FINISHED else None,
        error=error,
    )
