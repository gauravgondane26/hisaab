"""Week 3's acceptance test: a correction made through the API shows up as an eval case and
is scored in the next eval run. Every step is the real code path; only OCR and the model are
fakes (root conftest)."""

from pathlib import Path

from sqlalchemy import select

from eval.runner.config import EvalConfig
from eval.runner.run import run_eval
from hisaab_api.models import EvalCase, EvalResult
from hisaab_worker.jobs import process

INVOICE = Path(__file__).resolve().parents[2] / "datasets" / "synthetic-v1" / "0002.pdf"
CORRECTIONS = EvalConfig(name="cheap-only", dataset="corrections", mode="single", tier="cheap")


def test_correction_becomes_an_eval_case_and_is_scored_in_the_next_run(
    client, session, store, llm, engine_factory
) -> None:
    # Upload, then the worker's job: OCR, cheap tier, cascade. The fake OCR reads only the
    # invoice number, so most fields end up needing review.
    upload = client.post(
        "/documents", files={"file": ("a.pdf", INVOICE.read_bytes(), "application/pdf")}
    )
    doc_id = upload.json()["id"]
    process(doc_id, session, store, engine_factory(), llm)
    detail = client.get(f"/documents/{doc_id}").json()
    assert detail["status"] == "needs_review"
    model_value = {f["field_name"]: f["value"] for f in detail["final_fields"]}

    # A reviewer corrects one field (to a value the model can't have read) and accepts another.
    assert (
        client.post(
            f"/documents/{doc_id}/corrections",
            json={"field_name": "seller_name", "value": "Reviewer Says Ltd"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/documents/{doc_id}/accept", json={"field_names": ["grand_total"]}
        ).status_code
        == 200
    )

    session.expire_all()
    cases = {
        c.field_name: (c.expected_value, c.origin)
        for c in session.scalars(select(EvalCase).where(EvalCase.document_id == doc_id))
    }
    assert cases == {
        "seller_name": ("Reviewer Says Ltd", "correction"),
        "grand_total": (model_value["grand_total"], "correction"),
    }

    # The next eval run on the reviewed uploads scores exactly those cases, against the
    # reviewer's values: the model still reads the true seller name, so it's now wrong.
    run = run_eval(CORRECTIONS, session, store, engine_factory(), llm, git_sha="e2e")
    results = {
        r.field_name: r
        for r in session.scalars(select(EvalResult).where(EvalResult.run_id == run.id))
    }
    assert set(results) == {"seller_name", "grand_total"}
    assert results["seller_name"].expected == "Reviewer Says Ltd"
    assert results["seller_name"].correct is False
    assert results["grand_total"].correct is True
    assert str(results["grand_total"].document_id) == doc_id  # the uploaded document
