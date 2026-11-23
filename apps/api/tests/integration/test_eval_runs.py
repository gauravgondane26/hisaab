import uuid
from decimal import Decimal

import pytest
from rq import Queue

import hisaab_api.queue as queue_module
from hisaab_api.main import app
from hisaab_api.models import Document, EvalResult, EvalRun
from hisaab_api.queue import EVAL_QUEUE, RUN_EVAL, enqueue_document, get_eval_queue
from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.api import EvalRunSummary

CHECKS = (*SCALAR_FIELDS, "line_item_count", "line_items_sum")


def _doc(session) -> uuid.UUID:
    doc = Document(
        storage_key=f"datasets/test/{uuid.uuid4()}.pdf",
        filename="0001.pdf",
        content_type="application/pdf",
        status="done",
    )
    session.add(doc)
    session.flush()
    return doc.id


def _run(
    session,
    name: str,
    docs: list,
    wrong: set,
    cascade: dict | None = None,
    dataset: str = "synthetic-v1",
    trigger: str = "cli",
) -> int:
    """A run with a result for every check of every document. `wrong` holds (doc, check)
    pairs; `cascade` maps (doc, check) to (tier_used, needs_review), default (cheap, False)."""
    mode = {"mode": "cascade", "threshold": "0.8"} if cascade is not None else {"tier": "cheap"}
    run = EvalRun(
        config_name=name,
        config={"name": name, "dataset": dataset, "trigger": trigger, **mode},
        git_sha="abc123def4567890",
        document_count=len(docs),
        total_cost_usd=Decimal("0.003"),
        cost_by_tier={"cheap": "0.003000"},
    )
    session.add(run)
    session.flush()
    for doc in docs:
        for check in CHECKS:
            tier, review = (cascade or {}).get((doc, check), ("cheap", False))
            session.add(
                EvalResult(
                    run_id=run.id,
                    document_id=doc,
                    field_name=check,
                    predicted="x",
                    expected="x",
                    correct=(doc, check) not in wrong,
                    confidence=Decimal("0.75") if (doc, check) in wrong else Decimal("1.0"),
                    tier_used=tier,
                    needs_review=review if cascade is not None else None,
                    cost_usd=Decimal("0.0001"),
                )
            )
    session.commit()
    return run.id


@pytest.fixture
def runs(session) -> tuple[int, int, uuid.UUID, uuid.UUID]:
    a, b = _doc(session), _doc(session)
    single = _run(session, "cheap-only", [a, b], wrong={(b, "grand_total"), (b, "line_items_sum")})
    cascade = _run(
        session,
        "cascade-0.8",
        [a, b],
        wrong={(a, "seller_name"), (b, "grand_total")},
        cascade={(a, "seller_name"): ("strong", True)},  # escalated, still unsure: review
    )
    return single, cascade, a, b


def test_list_is_newest_first_with_summary_metrics(client, runs) -> None:
    single, cascade, *_ = runs
    listed = client.get("/eval/runs").json()
    assert [r["id"] for r in listed] == [cascade, single]
    assert set(listed[1]) == set(EvalRunSummary.model_fields)  # no per-field detail
    assert listed[1] | {"created_at": None} == {
        "id": single,
        "config_name": "cheap-only",
        "dataset": "synthetic-v1",
        "git_sha": "abc123def4567890",
        "created_at": None,
        "document_count": 2,
        "total_cost_usd": "0.003000",
        "cost_per_document_usd": "0.001500",
        "scalar_accuracy": {"hits": 21, "total": 22},
        "document_accuracy": {"hits": 1, "total": 2},  # b got grand_total wrong
    }
    assert [r["id"] for r in client.get("/eval/runs?limit=1").json()] == [cascade]


def test_single_tier_run_detail(client, runs) -> None:
    single, *_ = runs
    detail = client.get(f"/eval/runs/{single}").json()
    assert detail["routing"] is None
    assert detail["config"]["tier"] == "cheap"
    assert detail["cost_by_tier"] == {"cheap": "0.003000"}
    fields = {f["field_name"]: f["correct"] for f in detail["fields"]}
    assert list(fields) == list(CHECKS)
    assert fields["grand_total"] == {"hits": 1, "total": 2}
    assert fields["line_items_sum"] == {"hits": 1, "total": 2}
    assert fields["seller_name"] == {"hits": 2, "total": 2}


def test_cascade_run_detail_has_routing_rates(client, runs) -> None:
    _, cascade, *_ = runs
    detail = client.get(f"/eval/runs/{cascade}").json()
    # 12 routed fields per document: the scalars plus line items (via line_item_count)
    assert detail["routing"] == {
        "escalated_fields": {"hits": 1, "total": 24},
        "escalated_documents": {"hits": 1, "total": 2},
        "review_fields": {"hits": 1, "total": 24},
        "review_documents": {"hits": 1, "total": 2},
        "wrong_unflagged": 1,  # b's grand_total; a's seller_name went to review
    }


def test_cascade_run_detail_has_per_field_routing(client, runs) -> None:
    _, cascade, *_ = runs
    fields = {f["field_name"]: f for f in client.get(f"/eval/runs/{cascade}").json()["fields"]}
    assert fields["seller_name"] | {"correct": None} == {
        "field_name": "seller_name",
        "correct": None,
        "escalated": 1,
        "needs_review": 1,
        "wrong_unflagged": 0,
    }
    assert fields["grand_total"]["wrong_unflagged"] == 1
    assert fields["line_items_sum"]["escalated"] is None  # not a routed field


def test_calibration_buckets_routed_fields_by_confidence(client, runs) -> None:
    single, cascade, *_ = runs
    buckets = client.get(f"/eval/runs/{cascade}").json()["calibration"]
    assert [(b["low"], b["high"]) for b in buckets] == [
        ("0", "0.5"),
        ("0.5", "0.6"),
        ("0.6", "0.7"),
        ("0.7", "0.8"),
        ("0.8", "0.9"),
        ("0.9", "1.0"),
    ]
    by_low = {b["low"]: b["correct"] for b in buckets}
    assert by_low["0.7"] == {"hits": 0, "total": 2}  # the two wrong fields, at 0.75
    assert by_low["0.9"] == {"hits": 22, "total": 22}  # confidence 1.0 joins the top bucket
    # line_items_sum isn't a routed field, so b's wrong sum is not counted
    single_by_low = {
        b["low"]: b["correct"] for b in client.get(f"/eval/runs/{single}").json()["calibration"]
    }
    assert single_by_low["0.7"] == {"hits": 0, "total": 1}
    assert single_by_low["0.9"] == {"hits": 23, "total": 23}


def test_dashboard_has_the_latest_cited_run_of_each_config_on_a_dataset(client, session) -> None:
    docs = [_doc(session), _doc(session)]
    _run(session, "cheap-only", docs, {(docs[0], "invoice_number")})  # superseded below
    cheap = _run(session, "cheap-only", docs, set())
    cascade = _run(session, "cascade-0.8", docs, set(), cascade={})
    _run(session, "cheap-only", docs, set(), dataset="synthetic-scan")
    _run(session, "cheap-only", docs, set(), trigger="queued")  # queued runs aren't cited

    body = client.get("/eval/dashboard", params={"dataset": "synthetic-v1"}).json()

    assert body["datasets"] == ["synthetic-scan", "synthetic-v1"]
    assert body["dataset"] == "synthetic-v1"
    assert [r["id"] for r in body["runs"]] == [cascade, cheap]  # by config name
    detail = client.get(f"/eval/runs/{cheap}").json()
    assert body["runs"][1] == detail  # the same summary as the run endpoint
    assert body["runs"][0]["routing"] is not None
    assert body["runs"][0]["calibration"]


def test_dashboard_defaults_to_the_dataset_with_the_most_configs(client, session) -> None:
    docs = [_doc(session)]
    _run(session, "cheap-only", docs, set(), dataset="synthetic-scan")
    _run(session, "strong-only", docs, set(), dataset="synthetic-scan")
    _run(session, "cheap-only", docs, set())  # newest, but only one config on synthetic-v1

    assert client.get("/eval/dashboard").json()["dataset"] == "synthetic-scan"


def test_dashboard_without_runs_is_empty_and_unknown_dataset_is_404(client, session) -> None:
    assert client.get("/eval/dashboard").json() == {"datasets": [], "dataset": None, "runs": []}
    resp = client.get("/eval/dashboard", params={"dataset": "nope"})
    assert resp.status_code == 404


def test_unknown_run_is_404(client) -> None:
    assert client.get("/eval/runs/999999").status_code == 404


# --- queued runs (POST /eval/runs, GET /eval/jobs/{id}) ---


def fake_eval(config_name: str, dataset: str | None) -> int:
    """Stands in for eval.runner.jobs.run_config, which needs the eval worker."""
    if config_name == "broken":
        raise FileNotFoundError(f"no config {config_name}")
    return 42


@pytest.fixture
def eval_queue(client, queue) -> Queue:
    q = Queue(EVAL_QUEUE, connection=queue.connection)  # test Redis, flushed by `queue`
    app.dependency_overrides[get_eval_queue] = lambda: q
    return q


def test_start_run_queues_a_job_for_the_eval_worker(client, eval_queue) -> None:
    resp = client.post("/eval/runs", json={"config_name": "cascade-0.8", "dataset": "corrections"})
    assert resp.status_code == 202
    body = resp.json()
    assert body | {"id": None} == {
        "id": None,
        "status": "queued",
        "config_name": "cascade-0.8",
        "dataset": "corrections",
        "run_id": None,
        "error": None,
    }
    job = eval_queue.fetch_job(body["id"])
    assert (job.func_name, list(job.args), job.timeout) == (
        RUN_EVAL,
        ["cascade-0.8", "corrections"],
        3600,
    )
    assert client.get(f"/eval/jobs/{body['id']}").json() == body


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"config_name": "../secrets"},
        {"config_name": "Cheap Only"},
        {"config_name": "cheap-only", "dataset": "../../etc"},
        {"config_name": "cheap-only", "dataset": "a.b"},
    ],
)
def test_start_run_rejects_bad_names(client, eval_queue, body: dict) -> None:
    assert client.post("/eval/runs", json=body).status_code == 422
    assert eval_queue.count == 0


def test_job_reports_the_new_run_or_the_error(client, queue, monkeypatch) -> None:
    sync = Queue(EVAL_QUEUE, connection=queue.connection, is_async=False)  # runs on enqueue
    app.dependency_overrides[get_eval_queue] = lambda: sync
    monkeypatch.setattr(
        queue_module, "RUN_EVAL", "apps.api.tests.integration.test_eval_runs.fake_eval"
    )

    done = client.post("/eval/runs", json={"config_name": "cheap-only"}).json()
    assert (done["status"], done["run_id"], done["error"]) == ("finished", 42, None)
    failed = client.post("/eval/runs", json={"config_name": "broken"}).json()
    assert (failed["status"], failed["run_id"]) == ("failed", None)
    assert failed["error"] == "FileNotFoundError: no config broken"
    assert client.get(f"/eval/jobs/{failed['id']}").json() == failed


def test_unknown_and_other_queues_jobs_are_404(client, eval_queue, queue) -> None:
    assert client.get("/eval/jobs/nope").status_code == 404
    document_job = enqueue_document(queue, uuid.uuid4())
    assert client.get(f"/eval/jobs/{document_job.id}").status_code == 404
