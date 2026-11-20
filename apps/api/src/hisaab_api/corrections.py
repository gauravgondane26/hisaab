"""Human review of final fields (PLAN.md section 7, step 6): corrections and acceptances.
Every reviewed value becomes an eval case (origin `correction`)."""

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from hisaab_api.db import get_session
from hisaab_api.documents import document_detail
from hisaab_api.models import Correction, Document, EvalCase, FinalField
from hisaab_api.storage import ObjectStore, get_store
from hisaab_schemas import LineItem
from hisaab_schemas.api import AcceptIn, CorrectionIn, CorrectionOut, DocumentDetail
from hisaab_schemas.invoice import AMOUNT_FIELDS
from hisaab_validators.gstin import GSTIN_FIELDS, gstin_error
from hisaab_validators.normalize import normalize_amount, normalize_date, normalize_gstin
from hisaab_validators.required import REQUIRED_FIELDS

router = APIRouter(prefix="/documents", tags=["corrections"])

_LINE_ITEMS = TypeAdapter(list[LineItem])


def canonical_value(field: str, raw: str | None) -> str | None:
    """`raw` as the worker stores a model's value (amounts to 2 places, ISO date, uppercase
    GSTIN, line items as JSON), or ValueError saying why it can't be that field.

    Stricter than extraction on purpose: a reviewer's value becomes ground truth, so a GSTIN
    must pass its checksum (a typo is far likelier than a misprinted GSTIN) and amounts can't
    be negative. A future date is allowed: it's a validator finding, not proof of a typo.
    """
    if field == "line_items":
        try:
            items = _LINE_ITEMS.validate_json(raw or "")
        except ValidationError as exc:
            raise ValueError(f"not a JSON array of line items ({exc.errors()[0]['msg']})") from None
        return json.dumps([_line_item(item).model_dump(mode="json") for item in items])

    text = " ".join((raw or "").split())
    if not text:
        if field in REQUIRED_FIELDS:
            raise ValueError("required, can't be empty")
        return None
    if field in AMOUNT_FIELDS:
        amount = normalize_amount(text)
        if amount < 0:
            raise ValueError("an amount can't be negative")
        return f"{amount:.2f}"
    if field == "invoice_date":
        return normalize_date(text).isoformat()
    if field in GSTIN_FIELDS:
        gstin = normalize_gstin(text)
        if error := gstin_error(gstin):
            raise ValueError(f"invalid GSTIN: {error}")
        return gstin
    return text


def _line_item(item: LineItem) -> LineItem:
    return LineItem(
        description=" ".join(item.description.split()),
        hsn_sac=item.hsn_sac.strip(),
        quantity=normalize_amount(item.quantity),
        rate=normalize_amount(item.rate),
        taxable_value=normalize_amount(item.taxable_value),
    )


@router.post(
    "/{document_id}/corrections",
    status_code=status.HTTP_201_CREATED,
    response_model=CorrectionOut,
)
def correct_field(
    document_id: uuid.UUID,
    body: CorrectionIn,
    session: Annotated[Session, Depends(get_session)],
) -> CorrectionOut:
    """Set one final field to a reviewer's value. The correction row, the final field (now
    `human`, no longer `needs_review`) and its eval case are written in one transaction."""
    doc = _locked_document(session, document_id)
    try:
        value = canonical_value(body.field_name, body.value)
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{body.field_name}: {exc}"
        ) from None
    final = _final_field(session, doc, body.field_name)

    correction = Correction(
        document_id=doc.id, field_name=body.field_name, old_value=final.value, new_value=value
    )
    final.value, final.accepted_from_tier, final.needs_review = value, "human", False
    session.add(correction)
    _record_eval_cases(session, final)
    _finish_review(session, doc)
    session.commit()
    return CorrectionOut.model_validate(correction, from_attributes=True)


@router.post("/{document_id}/accept", response_model=DocumentDetail)
def accept_fields(
    document_id: uuid.UUID,
    body: AcceptIn,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[ObjectStore, Depends(get_store)],
) -> DocumentDetail:
    """Confirm fields as they stand: each leaves review and becomes an eval case, keeping the
    tier that produced it. Nothing was edited, so no correction is written. All or nothing."""
    doc = _locked_document(session, document_id)
    for field in dict.fromkeys(body.field_names):
        final = _final_field(session, doc, field)
        # A value a correction could not set can't be accepted either.
        try:
            canonical_value(field, final.value)
        except ValueError as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: {exc}; correct it instead"
            ) from None
        final.needs_review = False
        _record_eval_cases(session, final)
    _finish_review(session, doc)
    session.commit()
    return document_detail(session, store, doc)


def _finish_review(session: Session, doc: Document) -> None:
    """A document under review is `done` once none of its fields needs review."""
    if doc.status == "needs_review" and not session.scalar(
        select(exists().where(FinalField.document_id == doc.id, FinalField.needs_review.is_(True)))
    ):
        doc.status = "done"


def _locked_document(session: Session, document_id: uuid.UUID) -> Document:
    # Review writes lock the document row, as the worker does, so concurrent edits of one
    # document run one after another and each sees what the previous one wrote.
    doc = session.get(Document, document_id, with_for_update=True)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return doc


def _final_field(session: Session, doc: Document, field: str) -> FinalField:
    final = session.scalars(
        select(FinalField).where(FinalField.document_id == doc.id, FinalField.field_name == field)
    ).one_or_none()
    if final is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"document is {doc.status}: no final fields to review yet"
        )
    return final


def eval_checks(field: str, value: str | None) -> dict[str, str | None]:
    """The eval checks a reviewed value settles, as the scorer compares them: a scalar field
    is its own check; line items settle `line_item_count` and `line_items_sum`."""
    if field != "line_items":
        return {field: value}
    items = _LINE_ITEMS.validate_json(value or "[]")
    total = f"{sum(i.taxable_value for i in items):.2f}" if items else None
    return {"line_item_count": str(len(items)), "line_items_sum": total}


def _record_eval_cases(session: Session, final: FinalField) -> None:
    """Upsert the field's eval cases (origin `correction`); a later review of the field wins."""
    rows = [
        {
            "document_id": final.document_id,
            "field_name": check,
            "expected_value": expected,
            "origin": "correction",
        }
        for check, expected in eval_checks(final.field_name, final.value).items()
    ]
    stmt = insert(EvalCase).values(rows)
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=["document_id", "field_name"],
            set_={"expected_value": stmt.excluded.expected_value, "origin": "correction"},
        )
    )
