import json
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from eval.runner import jobs
from eval.runner.config import EvalConfig
from eval.runner.report import report
from eval.runner.run import BudgetError, run_eval
from eval.runner.scoring import is_correct, predicted_value
from eval.runner.seed import expected_values, seed_dataset
from hisaab_api.models import (
    Document,
    EvalCase,
    EvalResult,
    EvalRun,
    ExtractionAttempt,
    FieldValue,
    FinalField,
)
from hisaab_schemas import SCALAR_FIELDS, InvoiceExtraction
from hisaab_schemas.ocr import OCRResult
from hisaab_worker.pipeline import ocr_key

DATASET = Path(__file__).resolve().parents[2] / "datasets" / "synthetic-v1"
CHECKS_PER_DOC = len(SCALAR_FIELDS) + 2  # + line_item_count, line_items_sum
CONFIG = EvalConfig(name="cheap-only", dataset="synthetic-v1", mode="single", tier="cheap")


def truth(doc_id: str) -> InvoiceExtraction:
    return InvoiceExtraction.model_validate_json((DATASET / f"{doc_id}.json").read_text())


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


# --- scoring (no services needed) ---


def test_perfect_prediction_scores_every_check_correct() -> None:
    t = truth("0003")
    for check, expected in expected_values(t).items():
        assert is_correct(check, predicted_value(t, check), expected), check


@pytest.mark.parametrize(
    ("check", "predicted", "expected", "correct"),
    [
        (
            "seller_name",
            "  sood   AGENCIES ",
            "Sood Agencies",
            True,
        ),  # names: case/space-insensitive
        ("seller_gstin", "07EDRPEO846V7ZF", "07EDRPE0846V7ZF", False),  # O vs 0 is wrong
        ("grand_total", None, "626271.00", False),
        ("igst", "0.00", "0.00", True),
        ("line_items_sum", "1000.99", "1000.00", True),  # within ±1.00
        ("line_items_sum", "1001.01", "1000.00", False),
    ],
)
def test_scoring_rules(check: str, predicted, expected, correct: bool) -> None:
    assert is_correct(check, predicted, expected) is correct


def test_config_file_loads() -> None:
    path = Path(__file__).resolve().parents[2] / "configs" / "cheap-only.yaml"
    assert EvalConfig.load(path) == CONFIG  # gstin_repair defaults to true
    assert EvalConfig.load(path, "synthetic-heavy").dataset == "synthetic-heavy"


@pytest.mark.parametrize("threshold", ["0.6", "0.7", "0.8", "0.9"])
def test_cascade_configs_load(threshold: str) -> None:
    path = Path(__file__).resolve().parents[2] / "configs" / f"cascade-{threshold}.yaml"
    config = EvalConfig.load(path)
    assert (config.mode, config.threshold, config.tier) == ("cascade", Decimal(threshold), None)


@pytest.mark.parametrize(
    "fields",
    [
        {"mode": "single"},  # no tier
        {"mode": "single", "tier": "cheap", "threshold": "0.8"},
        {"mode": "cascade"},  # no threshold
        {"mode": "cascade", "threshold": "0.8", "tier": "cheap"},
    ],
)
def test_config_rejects_mixed_modes(fields: dict) -> None:
    with pytest.raises(ValueError):
        EvalConfig(name="x", dataset="synthetic-v1", **fields)


# --- seeding and runs (need Postgres + object store) ---


def test_seeding_is_idempotent(session, store) -> None:
    seed_dataset(session, store, "synthetic-v1")
    seed_dataset(session, store, "synthetic-v1")
    assert count(session, Document) == 20
    assert count(session, EvalCase) == 20 * CHECKS_PER_DOC
    case = session.scalars(
        select(EvalCase).where(EvalCase.field_name == "grand_total").limit(1)
    ).one()
    assert case.origin == "seed"


def test_eval_run_writes_only_eval_tables(session, store, llm, engine_factory) -> None:
    run = run_eval(CONFIG, session, store, engine_factory(), llm, git_sha="abc123")

    assert (run.config_name, run.git_sha, run.document_count) == ("cheap-only", "abc123", 20)
    assert run.config["tier"] == "cheap"
    assert run.config["ocr_engine"] == "fake"  # which OCR produced the inputs
    assert run.config["trigger"] == "cli"
    results = session.scalars(select(EvalResult).where(EvalResult.run_id == run.id)).all()
    assert len(results) == 20 * CHECKS_PER_DOC
    # Each fake call costs 1500*$1 + 600*$5 per million = $0.0045; the cheap tier samples twice.
    assert run.total_cost_usd == Decimal("0.0045") * 20  # one cheap sample (decision 012)
    assert all(r.confidence is not None for r in results)
    assert all(set(r.signals) == {"validator", "ocr", "model"} for r in results)
    assert abs(sum(r.cost_usd for r in results) - run.total_cost_usd) < Decimal("0.0001")
    # The fake always answers with invoice 0002's ground truth, so 0002 scores perfectly.
    doc_0002 = session.scalars(select(Document).where(Document.filename == "0002.pdf")).one()
    assert all(r.correct for r in results if r.document_id == doc_0002.id)
    # Isolation: the eval never touches the production pipeline tables.
    assert count(session, ExtractionAttempt) == count(session, FieldValue) == 0
    assert count(session, FinalField) == 0


def test_second_run_reuses_cached_ocr(session, store, llm, engine_factory) -> None:
    run_eval(CONFIG, session, store, engine_factory(), llm, git_sha="a")
    second_engine = engine_factory()
    run_eval(CONFIG, session, store, second_engine, llm, git_sha="b")
    assert second_engine.calls == 0
    assert count(session, EvalRun) == 2


def test_report_shows_per_field_table(session, store, llm, engine_factory) -> None:
    run = run_eval(CONFIG, session, store, engine_factory(), llm, git_sha="abc123")
    md = report(session, run.id)
    assert "| `grand_total` |" in md
    assert "Document accuracy" in md and "Cost per document" in md
    assert "| Documents | 20 |" in md
    assert "· dataset `synthetic-v1` ·" in md
    assert json.dumps(run.config)  # snapshot is JSON


CASCADE = EvalConfig(name="cascade-0.8", dataset="synthetic-v1", mode="cascade", threshold="0.8")


def test_cascade_run_routes_fields_and_writes_only_eval_tables(
    session, store, llm, fake_provider, engine_factory
) -> None:
    llm.daily_cap_usd = Decimal("100")  # fake strong calls are priced high
    run = run_eval(CASCADE, session, store, engine_factory(), llm, git_sha="abc123")

    assert run.config["threshold"] == "0.8"
    results = session.scalars(select(EvalResult).where(EvalResult.run_id == run.id)).all()
    assert all(r.needs_review is not None for r in results)
    # The fake OCR holds only the invoice number: it stays with the cheap tier, while the
    # rest (not found in the OCR) escalate and, still not found, need review.
    by_field = {r.field_name: r for r in results if r.document_id == results[0].document_id}
    assert by_field["invoice_number"].tier_used == "cheap"
    assert by_field["seller_name"].tier_used == "strong"
    assert by_field["seller_name"].needs_review is True
    assert fake_provider.calls_by_model["fake-strong"] == 20
    # Per document: 2 cheap samples at $0.0045 + 1 strong call at 1500*$20 + 600*$100 per M.
    assert run.total_cost_usd == (Decimal("0.0045") + Decimal("0.09")) * 20
    assert run.cost_by_tier == {"cheap": "0.090000", "strong": "1.800000"}
    assert count(session, ExtractionAttempt) == count(session, FinalField) == 0

    md = report(session, run.id)
    # Per document, 3 of 12 fields stay cheap: the invoice number and 0002's zero CGST/SGST.
    assert "| Escalation rate (fields sent to the strong tier) | 180/240 (75.0%) |" in md
    assert "| Documents needing review | 20/20 (100.0%) |" in md
    assert "Wrong and not flagged for review" in md
    assert "| Cost by tier | cheap $0.090000, strong $1.800000 |" in md
    assert "| Field | Correct | Accuracy | Escalated | Review | Wrong, unflagged |" in md
    assert "| Confidence | Fields | Accuracy |" in md


def test_single_mode_report_has_no_routing_rows(session, store, llm, engine_factory) -> None:
    run = run_eval(CONFIG, session, store, engine_factory(), llm, git_sha="abc123")
    md = report(session, run.id)
    assert "Escalation rate" not in md and "Escalated" not in md
    assert "| Confidence | Fields | Accuracy |" in md  # calibration needs no routing


# --- the `corrections` dataset: uploads a human reviewed ---

CORRECTIONS = EvalConfig(name="cheap-only", dataset="corrections", mode="single", tier="cheap")


def _reviewed_upload(session, store, ocr_engine: str) -> Document:
    """An upload with its own OCR (from `ocr_engine`) and two correction-origin eval cases."""
    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        storage_key=f"documents/{doc_id}/original.pdf",
        filename="upload.pdf",
        content_type="application/pdf",
        status="done",
    )
    store.put(doc.storage_key, (DATASET / "0002.pdf").read_bytes(), "application/pdf")
    own_ocr = OCRResult(engine=ocr_engine, pages=[]).model_dump_json().encode()
    store.put(ocr_key(doc_id), own_ocr, "application/json")
    session.add(doc)
    session.flush()
    expected = expected_values(truth("0002"))
    for field in ("grand_total", "line_item_count"):
        session.add(
            EvalCase(
                document_id=doc_id,
                field_name=field,
                expected_value=expected[field],
                origin="correction",
            )
        )
    session.commit()
    return doc


def test_corrections_run_scores_reviewed_uploads_only(session, store, llm, engine_factory) -> None:
    seed_dataset(session, store, "synthetic-v1")  # seed documents must stay out of it
    doc = _reviewed_upload(session, store, ocr_engine="older-engine")
    engine = engine_factory()
    run = run_eval(CORRECTIONS, session, store, engine, llm, git_sha="abc123")

    assert (run.document_count, run.config["dataset"]) == (1, "corrections")
    results = session.scalars(select(EvalResult).where(EvalResult.run_id == run.id)).all()
    assert {(r.document_id, r.field_name) for r in results} == {
        (doc.id, "grand_total"),
        (doc.id, "line_item_count"),
    }
    assert all(r.correct for r in results)  # the fake answers with 0002's ground truth
    assert "· dataset `corrections` ·" in report(session, run.id)


def test_corrections_run_never_overwrites_an_uploads_ocr(
    session, store, llm, engine_factory
) -> None:
    doc = _reviewed_upload(session, store, ocr_engine="older-engine")
    engine = engine_factory()
    run_eval(CORRECTIONS, session, store, engine, llm, git_sha="a")

    # OCR from the current engine went to eval-ocr/; the upload's own is untouched.
    assert engine.calls == 1
    own = OCRResult.model_validate_json(store.get(ocr_key(doc.id)))
    assert own.engine == "older-engine"
    cached = OCRResult.model_validate_json(store.get(ocr_key(doc.id, "eval-ocr")))
    assert cached.engine == engine.name
    assert cached.pages[0].image_key.startswith("eval-ocr/")

    second = engine_factory()
    run_eval(CORRECTIONS, session, store, second, llm, git_sha="b")
    assert second.calls == 0  # reused from eval-ocr/


def test_corrections_run_reuses_an_uploads_ocr_from_the_same_engine(
    session, store, llm, engine_factory
) -> None:
    engine = engine_factory()
    _reviewed_upload(session, store, ocr_engine=engine.name)
    run_eval(CORRECTIONS, session, store, engine, llm, git_sha="a")
    assert engine.calls == 0


def test_a_dataset_without_documents_records_no_run(session, store, llm, engine_factory) -> None:
    for config in (CORRECTIONS, CONFIG.model_copy(update={"dataset": "no-such-folder"})):
        with pytest.raises(ValueError, match="has no documents"):
            run_eval(config, session, store, engine_factory(), llm, git_sha="a")
    assert count(session, EvalRun) == 0


def test_queued_job_runs_a_config_file(
    session, store, llm, engine, engine_factory, monkeypatch
) -> None:
    _reviewed_upload(session, store, ocr_engine="fake")
    for name, fake in {
        "get_engine": lambda: engine,
        "get_store": lambda: store,
        "get_ocr_engine": engine_factory,
        "get_llm_client": lambda: llm,
    }.items():
        monkeypatch.setattr(jobs, name, fake)
    monkeypatch.setenv("GIT_SHA", "abc123-dirty")

    run = session.get(EvalRun, jobs.run_config("cheap-only", "corrections"))
    assert (run.config_name, run.config["dataset"], run.git_sha, run.document_count) == (
        "cheap-only",
        "corrections",
        "abc123-dirty",
        1,
    )
    assert run.config["trigger"] == "queued"
    assert "· queued (git from `make up`; don't cite)" in report(session, run.id)
    with pytest.raises(FileNotFoundError):
        jobs.run_config("no-such-config")


# --- budget check: a run that could hit the spend cap part-way is refused up front ---


def test_a_run_that_could_hit_the_spend_cap_is_refused(
    session, store, llm, fake_provider, engine_factory
) -> None:
    first = run_eval(CONFIG, session, store, engine_factory(), llm, git_sha="a")
    assert first.total_cost_usd == Decimal("0.09")  # $0.0045 per document
    calls = fake_provider.calls

    # Worst case for a rerun: 20 documents × ~$0.0045 + 25% ≈ $0.1125. Leave $0.10 of the cap.
    llm.daily_cap_usd = Decimal("0.19")
    with pytest.raises(BudgetError, match=r"exceeds the \$0\.100000 left"):
        run_eval(CONFIG, session, store, engine_factory(), llm, git_sha="b")
    assert fake_provider.calls == calls  # refused before any model call
    assert count(session, EvalRun) == 1

    llm.daily_cap_usd = Decimal("0.21")  # $0.12 left: fits
    run_eval(CONFIG, session, store, engine_factory(), llm, git_sha="c")
    assert count(session, EvalRun) == 2


def test_budget_estimate_falls_back_to_the_config_on_another_dataset(
    session, store, llm, engine_factory
) -> None:
    run_eval(CONFIG, session, store, engine_factory(), llm, git_sha="a")  # synthetic-v1
    _reviewed_upload(session, store, ocr_engine="fake")
    llm.daily_cap_usd = llm.ledger.spent_today() + Decimal("0.005")  # one document needs ~0.0056
    with pytest.raises(BudgetError, match="1 documents"):
        run_eval(CORRECTIONS, session, store, engine_factory(), llm, git_sha="b")
