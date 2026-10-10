import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, UTCDateTime


def uuid_str() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))  # administrator | operator | viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Batch(Base):
    __tablename__ = "batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    status: Mapped[str] = mapped_column(String(30), default="registered", index=True)
    submitted_by_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    submitted_by_name: Mapped[str] = mapped_column(String(120))
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    files: Mapped[list["BankFile"]] = relationship(
        back_populates="batch", lazy="selectin", order_by="BankFile.uploaded_at", cascade="all, delete-orphan"
    )


class BankFile(Base):
    __tablename__ = "bank_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    file_type: Mapped[str] = mapped_column(String(10))  # csv | json | excel
    file_size: Mapped[int] = mapped_column(Integer)
    file_hash: Mapped[str] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(50), default="web_upload")
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    progress_percentage: Mapped[float] = mapped_column(Float, default=0.0)
    current_stage: Mapped[str | None] = mapped_column(String(30), default="received")
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    predicted_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_records: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_record_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_record_count: Mapped[int] = mapped_column(Integer, default=0)
    anomaly_count: Mapped[int] = mapped_column(Integer, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    can_retry: Mapped[bool] = mapped_column(Boolean, default=False)

    batch: Mapped[Batch] = relationship(back_populates="files")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    file_id: Mapped[str] = mapped_column(ForeignKey("bank_files.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str] = mapped_column(String(36), default=uuid_str)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(30), default="processing")
    progress_percentage: Mapped[float] = mapped_column(Float, default=0.0)
    current_stage: Mapped[str | None] = mapped_column(String(30), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class ProcessingLog(Base):
    __tablename__ = "processing_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    file_id: Mapped[str] = mapped_column(ForeignKey("bank_files.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str | None] = mapped_column(String(30), nullable=True)
    level: Mapped[str] = mapped_column(String(10), default="info")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (Index("ix_tx_file_row", "source_file_id", "row_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    source_file_id: Mapped[str] = mapped_column(ForeignKey("bank_files.id", ondelete="CASCADE"), index=True)
    row_number: Mapped[int] = mapped_column(Integer)
    transaction_id: Mapped[str] = mapped_column(String(100), default="")
    # Full account numbers stay in raw_data only; every API response masks them.
    account_reference: Mapped[str] = mapped_column(String(40), default="")
    # Money is stored and served as a decimal string, never a float.
    amount: Mapped[str] = mapped_column(String(40), default="")
    currency: Mapped[str] = mapped_column(String(20), default="")
    transaction_timestamp: Mapped[str] = mapped_column(String(40), default="")
    transaction_type: Mapped[str] = mapped_column(String(40), default="")
    validation_status: Mapped[str] = mapped_column(String(10), default="valid", index=True)
    raw_data: Mapped[dict] = mapped_column(JSON, default=dict)


class ValidationError(Base):
    __tablename__ = "validation_errors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    file_id: Mapped[str] = mapped_column(ForeignKey("bank_files.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(10))  # file | record
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    field_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    original_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str] = mapped_column(String(50), index=True)
    error_message: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(10), index=True)
    suggested_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    resolution_status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CorrectionSuggestion(Base):
    __tablename__ = "correction_suggestions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    validation_error_id: Mapped[str] = mapped_column(ForeignKey("validation_errors.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("bank_files.id", ondelete="CASCADE"), index=True)
    field_name: Mapped[str] = mapped_column(String(50))
    original_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_value: Mapped[str] = mapped_column(Text)
    confidence_score: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(30))
    explanation: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Anomaly(Base):
    __tablename__ = "anomalies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    file_id: Mapped[str] = mapped_column(ForeignKey("bank_files.id", ondelete="CASCADE"), index=True)
    transaction_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    anomaly_type: Mapped[str] = mapped_column(String(50))
    severity: Mapped[str] = mapped_column(String(10), index=True)
    anomaly_score: Mapped[float] = mapped_column(Float)
    explanation: Mapped[str] = mapped_column(Text)
    recommended_action: Mapped[str] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ProcessingPrediction(Base):
    __tablename__ = "processing_predictions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    file_id: Mapped[str] = mapped_column(ForeignKey("bank_files.id", ondelete="CASCADE"), index=True)
    predicted_duration_seconds: Mapped[float] = mapped_column(Float)
    lower_bound_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    upper_bound_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    model_version: Mapped[str] = mapped_column(String(40))
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=True)
    predicted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    user_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[str] = mapped_column(String(40), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(254), nullable=True)
