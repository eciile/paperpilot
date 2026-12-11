"""Database models for PaperPilot."""

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SqlEnum,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    JSON
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

def utc_now() -> datetime:
    """Return the current UTC time timezone aware."""
    return datetime.now(timezone.utc)

class Base(DeclarativeBase):

    """Base class for PaperPilot database models."""

class OcrStatus(StrEnum):

    """Possible states of OCR processing attempts."""

    PENDING = "pending"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

class ExtractionStatus(StrEnum):
    """Possible states of a structured extraction attempt."""

    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

class DocumentRecord(Base):
    """metadata describing an accepted document"""
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
    )

class OcrResult(Base):
    """Persisted result of one OCR processing attempt."""

    __tablename__ = "ocr_results"

    __table_args__ = (
        CheckConstraint(
            (
                "average_confidence IS NULL "
                "OR (average_confidence >= 0.0 "
                "AND average_confidence <= 1.0)"
            ),
            name="ck_ocr_results_average_confidence",
        ),
        CheckConstraint(
            (
                "processing_time_ms IS NULL "
                "OR processing_time_ms >= 0"
            ),
            name="ck_ocr_results_processing_time_ms",
        ),
        Index(
            "ix_ocr_results_document_created_at",
            "document_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    document_id: Mapped[int] = mapped_column(
        ForeignKey(
            "documents.id",
            ondelete="CASCADE",
        ),
    )

    status: Mapped[OcrStatus] = mapped_column(
        SqlEnum(
            OcrStatus,
            name="ocr_status",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            values_callable=lambda enum_type: [
                member.value
                for member in enum_type
            ],
        ),
        default=OcrStatus.PENDING,
        index=True,
    )

    engine: Mapped[str] = mapped_column(String(100))

    text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    average_confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    processing_time_ms: Mapped[int | None] = mapped_column(
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

class ExtractionResult(Base):
    """Persisted structured extraction attempt."""

    __tablename__ = "extraction_results"

    __table_args__ = (
        CheckConstraint(
            (
                "processing_time_ms IS NULL "
                "OR processing_time_ms >= 0"
            ),
            name="ck_extraction_results_processing_time_ms",
        ),
        Index(
            "ix_extraction_results_document_created_at",
            "document_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    document_id: Mapped[int] = mapped_column(
        ForeignKey(
            "documents.id",
            ondelete="CASCADE",
        ),
    )

    ocr_result_id: Mapped[int] = mapped_column(
        ForeignKey(
            "ocr_results.id",
            ondelete="CASCADE",
        ),
    )

    status: Mapped[ExtractionStatus] = mapped_column(
        SqlEnum(
            ExtractionStatus,
            name="extraction_status",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            values_callable=lambda enum_type: [
                member.value
                for member in enum_type
            ],
        ),
        default=ExtractionStatus.PROCESSING,
        index=True,
    )

    extractor: Mapped[str] = mapped_column(
        String(100),
    )

    schema_version: Mapped[str] = mapped_column(
        String(20),
    )

    extracted_data: Mapped[dict[str, object] | None] = (
        mapped_column(
            JSON,
            nullable=True,
        )
    )

    processing_time_ms: Mapped[int | None] = mapped_column(
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

class OcrPage(Base):
    """Page provenance for newly processed OCR results."""
    __tablename__ = "ocr_pages"
    ocr_result_id: Mapped[int] = mapped_column(ForeignKey("ocr_results.id", ondelete="CASCADE"), primary_key=True)
    page_number: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)


class SearchChunk(Base):
    """Small local vector index; SQL transaction publishes a complete index."""
    __tablename__ = "search_chunks"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    ocr_result_id: Mapped[int] = mapped_column(ForeignKey("ocr_results.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(100))
    page_number: Mapped[int | None]
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(JSON)


class ProcurementSnapshot(Base):
    __tablename__ = 'procurement_snapshots'
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey('documents.id'), index=True)
    ocr_result_id: Mapped[int] = mapped_column(ForeignKey('ocr_results.id'))
    model: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AuditSnapshot(Base):
    __tablename__ = 'audit_snapshots'
    id: Mapped[int] = mapped_column(primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AuditReview(Base):
    __tablename__ = 'audit_reviews'
    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey('audit_snapshots.id'), index=True)
    decision: Mapped[str] = mapped_column(String(30))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
