"""Response models. Field names and shapes match frontend/src/types/index.ts exactly."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Paginated(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---- auth
class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class UserOut(ORM):
    id: str
    name: str
    email: str
    role: Literal["administrator", "operator", "viewer"]


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


# ---- files / batches
class BankFileOut(ORM):
    id: str
    batch_id: str
    original_filename: str
    file_type: str
    file_size: int
    file_hash: str
    source: str
    status: str
    progress_percentage: float
    current_stage: str | None
    uploaded_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    predicted_duration_seconds: float | None
    actual_duration_seconds: float | None
    total_records: int | None
    valid_record_count: int
    rejected_record_count: int
    anomaly_count: int
    error_summary: str | None
    retry_count: int
    can_retry: bool


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    submitted_by: str
    submitted_at: datetime
    file_count: int
    files: list[BankFileOut]

    @model_validator(mode="before")
    @classmethod
    def _from_orm(cls, v: Any) -> Any:
        if isinstance(v, dict):
            return v
        return {
            "id": v.id, "status": v.status, "submitted_by": v.submitted_by_name,
            "submitted_at": v.submitted_at, "file_count": len(v.files), "files": list(v.files),
        }


class ProcessingJobOut(ORM):
    id: str
    file_id: str
    task_id: str
    attempt_number: int
    status: str
    progress_percentage: float
    current_stage: str | None
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None


class ProcessingLogOut(ORM):
    id: str
    file_id: str
    stage: str | None
    level: str
    message: str
    created_at: datetime


class TransactionOut(ORM):
    id: str
    source_file_id: str
    row_number: int
    transaction_id: str
    account_reference: str
    amount: str
    currency: str
    transaction_timestamp: str
    transaction_type: str
    validation_status: Literal["valid", "rejected"]


# ---- validation & corrections
class ValidationErrorOut(BaseModel):
    id: str
    file_id: str
    record_id: str | None = None
    filename: str | None = None
    scope: str
    row_number: int | None
    field_name: str | None
    original_value: str | None
    error_code: str
    error_message: str
    severity: str
    suggested_value: str | None
    confidence_score: float | None
    resolution_status: str
    expected_columns: list[str] = Field(default_factory=list)


class CorrectionOut(BaseModel):
    id: str
    validation_error_id: str
    file_id: str
    field_name: str
    original_value: str | None
    suggested_value: str
    confidence_score: float
    method: str
    explanation: str
    status: str
    reviewed_by: str | None
    reviewed_at: datetime | None


class CorrectionEdit(BaseModel):
    value: str = Field(min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=500)
    file_id: str | None = Field(default=None, max_length=36)
    record_id: str | None = Field(default=None, max_length=36)
    field_name: str | None = Field(default=None, max_length=50)
    timezone: str | None = Field(default=None, max_length=64)


class CorrectionValidationOut(BaseModel):
    valid: bool
    message: str


class CorrectionJobOut(ProcessingJobOut):
    correction_id: str
    validation_error_id: str
    validation_result: Literal["pending", "passed", "failed"]
    anomaly_analysis_result: Literal["pending", "completed", "failed"]
    ai_analysis_status: Literal["advisory_only"] = "advisory_only"
    valid_record_count: int
    rejected_record_count: int
    anomaly_count: int


class AnomalyOut(BaseModel):
    id: str
    file_id: str
    filename: str | None = None
    transaction_reference: str | None
    row_number: int | None
    anomaly_type: str
    severity: str
    anomaly_score: float
    explanation: str
    recommended_action: str
    review_status: str
    detected_at: datetime


class AnomalyReview(BaseModel):
    review_status: Literal["pending", "reviewed", "dismissed", "escalated"]


# ---- AI
class PredictionOut(BaseModel):
    file_id: str
    predicted_duration_seconds: float
    lower_bound_seconds: float | None
    upper_bound_seconds: float | None
    model_version: str
    predicted_at: datetime
    is_fallback: bool


class ModelMetric(BaseModel):
    name: str
    value: float


class ModelStatusOut(BaseModel):
    model_name: Literal["processing_time", "anomaly_detection", "failure_prediction"]
    status: Literal["trained", "training", "insufficient_data", "unavailable"]
    version: str | None
    trained_at: datetime | None
    training_samples: int
    metrics: list[ModelMetric]
    message: str | None


class GeminiDiagnosis(BaseModel):
    explanation: str = Field(max_length=1200)
    likely_cause: str = Field(max_length=800)
    why_validation_failed: str = Field(max_length=800)
    suggested_correction: str | None = Field(default=None, max_length=200)
    recommended_resolution_steps: list[str] = Field(default_factory=list, max_length=6)
    potential_impact: str = Field(max_length=800)
    confidence: float = Field(ge=0.0, le=1.0)
    human_review_required: bool = True


class GeminiAnalysisOut(BaseModel):
    status: Literal["ok", "unavailable", "error"]
    model: str | None = None
    analysis: GeminiDiagnosis | None = None
    message: str | None = None


# ---- dashboard / analytics
class DashboardSummary(BaseModel):
    files_processed: int
    files_processing: int
    files_queued: int
    files_failed: int
    success_rate: float | None
    rejected_records: int
    open_errors: int
    resolved_errors: int
    rejected_errors: int
    files_with_anomalies: int
    avg_processing_seconds: float | None
    avg_predicted_seconds: float | None
    generated_at: datetime


class ThroughputPoint(BaseModel):
    date: str
    files_completed: int
    files_failed: int
    records_processed: int


class DurationPoint(BaseModel):
    file_id: str
    filename: str
    completed_at: datetime
    predicted_seconds: float | None
    actual_seconds: float


class ErrorBreakdown(BaseModel):
    by_code: list[dict[str, Any]]
    by_severity: list[dict[str, Any]]


# ---- audit / settings
class AuditLogOut(ORM):
    id: str
    user_id: str | None
    user_email: str | None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict
    created_at: datetime


class SettingsOut(BaseModel):
    max_retries: int
    anomaly_contamination: float
    max_file_size_mb: int
    max_files_per_batch: int
    worker_concurrency: int


class SettingsUpdate(BaseModel):
    max_retries: int | None = Field(default=None, ge=0, le=10)
    anomaly_contamination: float | None = Field(default=None, ge=0.005, le=0.25)
