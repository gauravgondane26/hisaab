"""Database tables (PLAN.md section 8). Alembic migrations in apps/api/alembic mirror these."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DOCUMENT_STATUSES = ("uploaded", "ocr_done", "extracted", "needs_review", "done", "failed")
# The worker's steps, keyed by the status each one starts from. A failed document records
# the step that failed; a retry resumes from that step's status.
PIPELINE_STEPS = {"uploaded": "ocr", "ocr_done": "extract", "extracted": "cascade"}
TIERS = ("cheap", "strong")
ACCEPTED_FROM = ("cheap", "strong", "human")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(_in("status", DOCUMENT_STATUSES), name="status_valid"),
        CheckConstraint(_in("failed_step", tuple(PIPELINE_STEPS.values())), name="step_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    filename: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(100))
    doc_type: Mapped[str] = mapped_column(String(50), default="gst_invoice")
    status: Mapped[str] = mapped_column(String(20), default="uploaded")
    # Set with status `failed`: which step failed and why (the exception, as text).
    failed_step: Mapped[str | None] = mapped_column(String(20))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExtractionAttempt(Base):
    __tablename__ = "extraction_attempts"
    __table_args__ = (
        # Idempotency: a job keyed on (document_id, tier) can only ever write one attempt.
        UniqueConstraint("document_id", "tier"),
        CheckConstraint(_in("tier", TIERS), name="tier_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    tier: Mapped[str] = mapped_column(String(10))
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(String(50))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    latency_ms: Mapped[int]
    raw_output: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FieldValue(Base):
    __tablename__ = "field_values"
    __table_args__ = (UniqueConstraint("attempt_id", "field_name"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("extraction_attempts.id", ondelete="CASCADE")
    )
    field_name: Mapped[str] = mapped_column(String(50))
    value: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    validator_passed: Mapped[bool | None]
    bbox: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class FinalField(Base):
    __tablename__ = "final_fields"
    __table_args__ = (
        UniqueConstraint("document_id", "field_name"),
        CheckConstraint(_in("accepted_from_tier", ACCEPTED_FROM), name="accepted_from_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(String(50))
    value: Mapped[str | None] = mapped_column(Text)
    accepted_from_tier: Mapped[str] = mapped_column(String(10))
    needs_review: Mapped[bool] = mapped_column(default=False)


class Correction(Base):
    """One human edit of a final field (PLAN.md section 7, step 6). Repeated edits of a
    field each add a row; `old_value` is the final value the edit replaced."""

    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(String(50))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


EVAL_ORIGINS = ("seed", "correction")


class EvalCase(Base):
    """One labeled expected value. `field_name` is a scalar field, or a derived check
    (`line_item_count`, `line_items_sum`)."""

    __tablename__ = "eval_cases"
    __table_args__ = (
        UniqueConstraint("document_id", "field_name"),
        CheckConstraint(_in("origin", EVAL_ORIGINS), name="origin_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(String(50))
    expected_value: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    config_name: Mapped[str] = mapped_column(String(100))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)  # full config snapshot
    git_sha: Mapped[str] = mapped_column(String(64))
    document_count: Mapped[int]
    total_cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    # {"cheap": "0.022", "strong": "0.017"}: model cost split by tier (W2D12)
    cost_by_tier: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvalResult(Base):
    """One scored field of one document in one run. `cost_usd` is the share of the model
    calls attributed to this field, so summing a run's results gives its total cost."""

    __tablename__ = "eval_results"
    __table_args__ = (UniqueConstraint("run_id", "document_id", "field_name"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("eval_runs.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(String(50))
    predicted: Mapped[str | None] = mapped_column(Text)
    expected: Mapped[str | None] = mapped_column(Text)
    correct: Mapped[bool]
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))  # for calibration
    # {"validator": "1", "ocr": "0.93", "model": "0.5"}: re-score without new model calls
    signals: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    tier_used: Mapped[str] = mapped_column(String(10))  # the tier whose value was scored
    needs_review: Mapped[bool | None]  # cascade runs only: routed to a human
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
