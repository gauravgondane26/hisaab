"""Request/response models for the HTTP API (TS types are generated from these in W3)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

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
    # Set while status is `failed`: the step that failed and why (`Type: message`).
    failed_step: Literal["ocr", "extract", "cascade"] | None = None
    failure_reason: str | None = None


class Spend(BaseModel):
    """Today's (UTC) model spend against MAX_DAILY_SPEND_USD. Once `capped`, model calls are
    refused until `resets_at`: documents that need one fail (step `extract` or `cascade`,
    reason `SpendCapExceeded: ...`) and can be retried after the reset."""

    day: date
    spent_usd: Decimal
    cap_usd: Decimal
    capped: bool
    resets_at: datetime


class DocumentListItem(DocumentSummary):
    """A queue row. `min_confidence` is the lowest confidence among the final fields, each
    taken from the tier that produced it; values set by a human have none. Null until the
    document has final fields."""

    field_count: int
    review_count: int
    min_confidence: Decimal | None


class BBox(BaseModel):
    """Where a field was read, in the pixels of page `page` (see `PageOut.width`/`height`)."""

    page: int
    x0: int
    y0: int
    x1: int
    y1: int


class FinalFieldOut(BaseModel):
    field_name: FieldName
    value: str | None
    accepted_from_tier: str
    needs_review: bool
    # The producing tier's confidence (decision 012's formula); a human value has none.
    confidence: Decimal | None = None
    # From the tier that produced the value; for a human value, where the model read the field
    # (strong tier first). Null when the value wasn't found in the OCR text.
    bbox: BBox | None = None


class PageOut(BaseModel):
    """A rendered page; `image_url` is relative to the API root."""

    number: int
    width: int
    height: int
    image_url: str


class DocumentDetail(DocumentSummary):
    pages: list[PageOut]  # empty until OCR has run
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


class Ratio(BaseModel):
    """`hits` out of `total`; the client turns it into a percentage."""

    hits: int
    total: int


class FieldResult(BaseModel):
    field_name: str  # a scalar field, or a line-item check: line_item_count, line_items_sum
    correct: Ratio
    # Cascade runs only, for routed fields (line items count once, via line_item_count):
    escalated: int | None = None  # sent to the strong tier
    needs_review: int | None = None  # routed to a human
    wrong_unflagged: int | None = None  # wrong and not routed to a human


class CalibrationBucket(BaseModel):
    """Routed fields whose confidence fell in [low, high) (the top bucket includes 1.0),
    and how many of them were correct. Well calibrated: accuracy close to the confidence."""

    low: Decimal
    high: Decimal
    correct: Ratio


class Routing(BaseModel):
    """Cascade runs only. Field rates are over routed fields: the scalars plus line items,
    scored once via `line_item_count`."""

    escalated_fields: Ratio  # sent to the strong tier
    escalated_documents: Ratio  # with any escalated field
    review_fields: Ratio
    review_documents: Ratio
    wrong_unflagged: int  # wrong values not routed to a human


class EvalRunSummary(BaseModel):
    id: int
    config_name: str
    dataset: str
    git_sha: str
    created_at: datetime
    document_count: int
    total_cost_usd: Decimal
    cost_per_document_usd: Decimal
    scalar_accuracy: Ratio
    document_accuracy: Ratio  # documents with every scalar field correct


class EvalRunDetail(EvalRunSummary):
    config: dict[str, Any]  # the run's full config snapshot
    cost_by_tier: dict[str, Decimal] | None
    routing: Routing | None
    fields: list[FieldResult]
    calibration: list[CalibrationBucket]


class Dashboard(BaseModel):
    """GET /eval/dashboard: the latest cited run of each config on one dataset, side by side
    (per-field accuracy, cost per document, routing rates and calibration are on each run)."""

    datasets: list[str]  # every dataset with a cited run, for the picker
    dataset: str | None  # None only when there are no runs at all
    runs: list[EvalRunDetail]  # one per config, by config name


class EvalRunIn(BaseModel):
    """A config in eval/configs/ (name without `.yaml`), run on its own dataset or on another:
    a folder under eval/datasets/, or `corrections` for the uploads a human reviewed."""

    config_name: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]*$", max_length=100)
    dataset: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_/-]*$", max_length=100)


class EvalJobOut(BaseModel):
    id: str
    status: str  # queued, started, finished, failed, ...
    config_name: str
    dataset: str | None
    run_id: int | None  # once finished
    error: str | None  # once failed: the exception's last line
