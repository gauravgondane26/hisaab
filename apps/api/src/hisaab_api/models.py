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
TIERS = ("cheap", "strong")
ACCEPTED_FROM = ("cheap", "strong", "human")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (CheckConstraint(_in("status", DOCUMENT_STATUSES), name="status_valid"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    filename: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(100))
    doc_type: Mapped[str] = mapped_column(String(50), default="gst_invoice")
    status: Mapped[str] = mapped_column(String(20), default="uploaded")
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
