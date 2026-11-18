"""Human corrections of final fields (PLAN.md section 7, step 6)."""

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.db import get_session
from hisaab_api.models import Correction, Document, FinalField
from hisaab_schemas import LineItem
from hisaab_schemas.api import CorrectionIn, CorrectionOut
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
    """Set one final field to a reviewer's value. The correction row and the final field
    (now `human`, no longer `needs_review`) are written in one transaction."""
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    try:
        value = canonical_value(body.field_name, body.value)
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{body.field_name}: {exc}"
        ) from None

    # Locked, so concurrent edits of one field each record the value they actually replaced.
    final = session.scalars(
        select(FinalField)
        .where(FinalField.document_id == doc.id, FinalField.field_name == body.field_name)
        .with_for_update()
    ).one_or_none()
    if final is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"document is {doc.status}: no final fields to correct yet"
        )

    correction = Correction(
        document_id=doc.id, field_name=body.field_name, old_value=final.value, new_value=value
    )
    final.value, final.accepted_from_tier, final.needs_review = value, "human", False
    session.add(correction)
    session.commit()
    return CorrectionOut.model_validate(correction, from_attributes=True)
