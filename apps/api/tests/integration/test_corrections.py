import json
import uuid

import pytest
from sqlalchemy import select

from hisaab_api.models import Correction, Document, EvalCase, FinalField

FINAL = {  # field: (value, accepted_from_tier, needs_review)
    "invoice_number": ("INV-1", "cheap", False),
    "grand_total": ("100.00", "strong", True),
    "seller_gstin": ("27AAPFU0939F1ZV", "cheap", False),
    "igst": ("0.00", "cheap", False),
    "line_items": ("[]", "cheap", True),
}


def _document(session, status: str = "needs_review", fields: dict = FINAL) -> uuid.UUID:
    doc = Document(
        storage_key=f"documents/{uuid.uuid4()}/original.pdf",
        filename="a.pdf",
        content_type="application/pdf",
        status=status,
    )
    session.add(doc)
    session.flush()
    for name, (value, tier, review) in fields.items():
        session.add(
            FinalField(
                document_id=doc.id,
                field_name=name,
                value=value,
                accepted_from_tier=tier,
                needs_review=review,
            )
        )
    session.commit()
    return doc.id


@pytest.fixture
def doc_id(session) -> uuid.UUID:
    return _document(session)


def correct(client, doc_id, field: str, value):
    return client.post(
        f"/documents/{doc_id}/corrections", json={"field_name": field, "value": value}
    )


def accept(client, doc_id, *fields: str):
    return client.post(f"/documents/{doc_id}/accept", json={"field_names": list(fields)})


def _final(session, doc_id, field: str) -> FinalField:
    session.expire_all()
    return session.scalars(
        select(FinalField).where(FinalField.document_id == doc_id, FinalField.field_name == field)
    ).one()


def _corrections(session, doc_id) -> list[tuple]:
    rows = session.scalars(
        select(Correction).where(Correction.document_id == doc_id).order_by(Correction.id)
    )
    return [(c.field_name, c.old_value, c.new_value) for c in rows]


def _eval_cases(session, doc_id) -> dict[str, tuple]:
    rows = session.scalars(select(EvalCase).where(EvalCase.document_id == doc_id))
    return {c.field_name: (c.expected_value, c.origin) for c in rows}


def _assert_unchanged(session, doc_id, fields: dict = FINAL) -> None:
    assert _corrections(session, doc_id) == []
    assert _eval_cases(session, doc_id) == {}
    for name, (value, tier, review) in fields.items():
        final = _final(session, doc_id, name)
        assert (final.value, final.accepted_from_tier, final.needs_review) == (value, tier, review)


def test_correction_updates_final_field_and_records_the_edit(client, session, doc_id) -> None:
    resp = correct(client, doc_id, "grand_total", "₹1,180.00")
    assert resp.status_code == 201
    body = resp.json()
    assert (body["document_id"], body["field_name"]) == (str(doc_id), "grand_total")
    assert (body["old_value"], body["new_value"]) == ("100.00", "1180.00")

    final = _final(session, doc_id, "grand_total")
    assert (final.value, final.accepted_from_tier, final.needs_review) == (
        "1180.00",
        "human",
        False,
    )
    assert _corrections(session, doc_id) == [("grand_total", "100.00", "1180.00")]
    # other fields untouched
    assert _final(session, doc_id, "line_items").needs_review is True


def test_repeated_edits_are_each_recorded(client, session, doc_id) -> None:
    assert correct(client, doc_id, "invoice_number", "INV-2").status_code == 201
    assert correct(client, doc_id, "invoice_number", "INV-3").status_code == 201
    assert correct(client, doc_id, "igst", "").status_code == 201  # cleared

    assert _final(session, doc_id, "invoice_number").value == "INV-3"
    assert _final(session, doc_id, "igst").value is None
    assert _corrections(session, doc_id) == [
        ("invoice_number", "INV-1", "INV-2"),
        ("invoice_number", "INV-2", "INV-3"),
        ("igst", "0.00", None),
    ]


def test_line_items_correction(client, session, doc_id) -> None:
    items = [
        {"description": "Rod", "hsn_sac": "7214", "quantity": 2, "rate": 50, "taxable_value": 100}
    ]
    resp = correct(client, doc_id, "line_items", json.dumps(items))
    assert resp.status_code == 201
    assert resp.json()["new_value"] == (
        '[{"description": "Rod", "hsn_sac": "7214", "quantity": "2.00", "rate": "50.00", '
        '"taxable_value": "100.00"}]'
    )
    assert _final(session, doc_id, "line_items").accepted_from_tier == "human"


@pytest.mark.parametrize(
    ("field", "value", "detail"),
    [
        ("total", "100", None),  # not a field: rejected by the schema
        ("line_item_count", "3", None),  # an eval check, not a field
        ("grand_total", "abc", "grand_total: not an amount"),
        ("seller_gstin", "27AAPFU0939F1ZW", "seller_gstin: invalid GSTIN"),
        ("invoice_number", None, "invoice_number: required"),
        ("line_items", "[1, 2]", "line_items: not a JSON array of line items"),
    ],
)
def test_invalid_field_or_value_changes_nothing(
    client, session, doc_id, field: str, value, detail: str | None
) -> None:
    resp = correct(client, doc_id, field, value)
    assert resp.status_code == 422
    if detail:
        assert resp.json()["detail"].startswith(detail)
    _assert_unchanged(session, doc_id)


def test_each_correction_records_or_updates_an_eval_case(client, session, doc_id) -> None:
    assert correct(client, doc_id, "grand_total", "1180").status_code == 201
    assert _eval_cases(session, doc_id) == {"grand_total": ("1180.00", "correction")}
    assert correct(client, doc_id, "grand_total", "1200").status_code == 201
    assert _eval_cases(session, doc_id) == {"grand_total": ("1200.00", "correction")}


def test_line_items_correction_records_count_and_sum(client, session, doc_id) -> None:
    item = {"description": "Rod", "hsn_sac": "7214", "quantity": 1, "rate": 1}
    items = [{**item, "taxable_value": 100}, {**item, "taxable_value": "50.5"}]
    assert correct(client, doc_id, "line_items", json.dumps(items)).status_code == 201
    assert _eval_cases(session, doc_id) == {
        "line_item_count": ("2", "correction"),
        "line_items_sum": ("150.50", "correction"),
    }
    # the scorer predicts no sum for no items, so the expectation matches that
    assert correct(client, doc_id, "line_items", "[]").status_code == 201
    assert _eval_cases(session, doc_id) == {
        "line_item_count": ("0", "correction"),
        "line_items_sum": (None, "correction"),
    }


def test_accept_confirms_fields_as_they_stand(client, session, doc_id) -> None:
    resp = accept(client, doc_id, "invoice_number", "grand_total", "line_items", "grand_total")
    assert resp.status_code == 200
    fields = {f["field_name"]: f for f in resp.json()["final_fields"]}
    assert fields["grand_total"] == {
        "field_name": "grand_total",
        "value": "100.00",
        "accepted_from_tier": "strong",  # the tier that produced the value
        "needs_review": False,
        "confidence": None,  # this document has no attempts
        "bbox": None,
    }
    assert _corrections(session, doc_id) == []  # nothing was edited
    assert _eval_cases(session, doc_id) == {
        "invoice_number": ("INV-1", "correction"),
        "grand_total": ("100.00", "correction"),
        "line_item_count": ("0", "correction"),
        "line_items_sum": (None, "correction"),
    }


@pytest.mark.parametrize(
    ("fields", "detail"),
    [
        (["seller_gstin"], "seller_gstin: invalid GSTIN"),
        (["invoice_number", "grand_total"], "grand_total: required"),  # all or nothing
    ],
)
def test_accept_refuses_what_a_correction_could_not_set(
    client, session, fields: list[str], detail: str
) -> None:
    bad = {
        **FINAL,
        "seller_gstin": ("27AAPFU0939F1ZW", "cheap", True),  # fails its checksum
        "grand_total": (None, "cheap", True),
    }
    doc_id = _document(session, fields=bad)
    resp = accept(client, doc_id, *fields)
    assert resp.status_code == 422
    assert resp.json()["detail"].startswith(detail)
    assert resp.json()["detail"].endswith("correct it instead")
    _assert_unchanged(session, doc_id, bad)


@pytest.mark.parametrize("body", [{}, {"field_names": []}, {"field_names": ["total"]}])
def test_accept_rejects_bad_requests(client, session, doc_id, body: dict) -> None:
    assert client.post(f"/documents/{doc_id}/accept", json=body).status_code == 422
    _assert_unchanged(session, doc_id)


def test_unknown_document_is_404(client) -> None:
    assert correct(client, uuid.uuid4(), "grand_total", "1").status_code == 404
    assert accept(client, uuid.uuid4(), "grand_total").status_code == 404


def test_document_without_final_fields_is_409(client, session) -> None:
    doc_id = _document(session, status="ocr_done", fields={})
    for resp in (correct(client, doc_id, "grand_total", "1"), accept(client, doc_id, "cgst")):
        assert resp.status_code == 409
        assert "ocr_done" in resp.json()["detail"]
    _assert_unchanged(session, doc_id, {})


def _status(session, doc_id) -> str:
    session.expire_all()
    return session.get(Document, doc_id).status


def test_document_is_done_once_no_field_needs_review(client, session, doc_id) -> None:
    # FINAL has two fields under review: grand_total and line_items
    assert correct(client, doc_id, "grand_total", "100").status_code == 201
    assert _status(session, doc_id) == "needs_review"
    assert accept(client, doc_id, "invoice_number").json()["status"] == "needs_review"

    assert accept(client, doc_id, "line_items").json()["status"] == "done"
    assert _status(session, doc_id) == "done"


def test_review_of_a_done_document_keeps_it_done(client, session) -> None:
    doc_id = _document(session, status="done")  # FINAL still flags two fields
    assert correct(client, doc_id, "invoice_number", "INV-9").status_code == 201
    assert _status(session, doc_id) == "done"


def test_failed_review_leaves_status_alone(client, session) -> None:
    # grand_total is the last field under review, and empty, so it can't be accepted
    last = {**FINAL, "grand_total": (None, "cheap", True), "line_items": ("[]", "cheap", False)}
    doc_id = _document(session, fields=last)
    assert correct(client, doc_id, "grand_total", "abc").status_code == 422
    assert accept(client, doc_id, "grand_total").status_code == 422
    assert _status(session, doc_id) == "needs_review"
