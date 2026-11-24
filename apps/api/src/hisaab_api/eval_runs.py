"""Eval runs over HTTP (PLAN.md section 9), and the run summary the markdown report renders."""

from bisect import bisect_right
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
    CalibrationBucket,
    Dashboard,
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
# Calibration buckets (PLAN.md section 10): below 0.5, then tenths up to 1.0.
BUCKETS = tuple(Decimal(x) for x in ("0", "0.5", "0.6", "0.7", "0.8", "0.9", "1.0"))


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
        fields=[_field_result(f, by_field[f], rows) for f in CHECKS if f in by_field],
        calibration=calibration(rows),
    )


def _ratio(hits: list[bool]) -> Ratio:
    return Ratio(hits=sum(hits), total=len(hits))


def _field_result(field: str, correct: list[bool], rows: Sequence[EvalResult]) -> FieldResult:
    routed = [
        r
        for r in rows
        if r.field_name == field and field in ROUTED_CHECKS and r.needs_review is not None
    ]
    if not routed:
        return FieldResult(field_name=field, correct=_ratio(correct))
    return FieldResult(
        field_name=field,
        correct=_ratio(correct),
        escalated=sum(r.tier_used == "strong" for r in routed),
        needs_review=sum(r.needs_review for r in routed),
        wrong_unflagged=sum(not r.correct and not r.needs_review for r in routed),
    )


def calibration(rows: Sequence[EvalResult]) -> list[CalibrationBucket]:
    """Accuracy per confidence bucket, over routed fields that carry a confidence."""
    hits: list[list[bool]] = [[] for _ in BUCKETS[:-1]]
    for r in rows:
        if r.field_name in ROUTED_CHECKS and r.confidence is not None:
            # bisect gives the bucket whose low edge is <= confidence; 1.0 joins the top one
            i = min(bisect_right(BUCKETS, r.confidence) - 1, len(hits) - 1)
            hits[i].append(r.correct)
    return [
        CalibrationBucket(low=low, high=high, correct=_ratio(h))
        for low, high, h in zip(BUCKETS, BUCKETS[1:], hits, strict=False)
    ]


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


def _results_by_run(session: Session, runs: Sequence[EvalRun]) -> dict[int, list[EvalResult]]:
    """Every result of these runs in one query, keyed by run id."""
    results: dict[int, list[EvalResult]] = defaultdict(list)
    for r in session.scalars(
        select(EvalResult).where(EvalResult.run_id.in_([run.id for run in runs]))
    ):
        results[r.run_id].append(r)
    return results


@router.get("/runs", response_model=list[EvalRunSummary])
def list_runs(
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[EvalRunSummary]:
    """Newest first."""
    runs = session.scalars(select(EvalRun).order_by(EvalRun.id.desc()).limit(limit)).all()
    results = _results_by_run(session, runs)
    return [summarize(run, results[run.id]) for run in runs]


@router.get("/runs/{run_id}", response_model=EvalRunDetail)
def get_run(run_id: int, session: Annotated[Session, Depends(get_session)]) -> EvalRunDetail:
    run = session.get(EvalRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "eval run not found")
    rows = session.scalars(select(EvalResult).where(EvalResult.run_id == run.id)).all()
    return summarize(run, rows)


def latest_runs(session: Session) -> dict[tuple[str, str], EvalRun]:
    """The newest cited run of each (config, dataset). Runs queued through the API are left
    out: they record the GIT_SHA of the last `make up`, so they aren't cited."""
    latest: dict[tuple[str, str], EvalRun] = {}
    for run in session.scalars(select(EvalRun).order_by(EvalRun.id)):
        if run.config.get("trigger") != "queued":
            latest[(run.config_name, run.config["dataset"])] = run  # by id: the last one wins
    return latest


@router.get("/dashboard", response_model=Dashboard)
def dashboard(
    session: Annotated[Session, Depends(get_session)], dataset: str | None = None
) -> Dashboard:
    """Configs compared on one dataset: by default the one with the most configs run."""
    latest = latest_runs(session)
    configs: dict[str, int] = defaultdict(int)
    newest: dict[str, int] = defaultdict(int)
    for (_, ds), run in latest.items():
        configs[ds] += 1
        newest[ds] = max(newest[ds], run.id)
    if dataset is None and configs:
        dataset = max(configs, key=lambda ds: (configs[ds], newest[ds]))
    elif dataset is not None and dataset not in configs:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no eval runs on that dataset")
    runs = sorted(
        (r for (_, ds), r in latest.items() if ds == dataset), key=lambda r: r.config_name
    )
    results = _results_by_run(session, runs)
    return Dashboard(
        datasets=sorted(configs),
        dataset=dataset,
        runs=[summarize(run, results[run.id]) for run in runs],
    )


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
