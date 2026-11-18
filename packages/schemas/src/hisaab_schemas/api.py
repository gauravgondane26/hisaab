"""Request/response models for the HTTP API (TS types are generated from these in W3)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from hisaab_schemas.invoice import SCALAR_FIELDS

FieldName = Literal[*SCALAR_FIELDS, "line_items"]


class DocumentCreated(BaseModel):
    id: uuid.UUID
    status: str


class DocumentSummary(BaseModel):
    id: uuid.UUID
    filename: str
    content_type: str
    doc_type: str
    status: str
    created_at: datetime


class FinalFieldOut(BaseModel):
    field_name: str
    value: str | None
    accepted_from_tier: str
    needs_review: bool


class DocumentDetail(DocumentSummary):
    final_fields: list[FinalFieldOut]


class CorrectionIn(BaseModel):
    """A reviewer's value for one field, as printed ("₹1,180.00", "17/12/2025") or canonical.
    Null or blank clears an optional field; `line_items` takes a JSON array of line items."""

    field_name: FieldName
    value: str | None


class AcceptIn(BaseModel):
    """Fields a reviewer confirms as they stand."""

    field_names: list[FieldName] = Field(min_length=1)


class CorrectionOut(BaseModel):
    id: int
    document_id: uuid.UUID
    field_name: str
    old_value: str | None
    new_value: str | None  # canonical: amounts to 2 places, ISO date, line items as JSON
    created_at: datetime
