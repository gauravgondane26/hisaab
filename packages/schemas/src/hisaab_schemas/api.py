"""Request/response models for the HTTP API (TS types are generated from these in W3)."""

import uuid
from datetime import datetime

from pydantic import BaseModel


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
