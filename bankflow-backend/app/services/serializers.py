from app.models import Anomaly, CorrectionSuggestion, ValidationError
from app.schemas import AnomalyOut, CorrectionOut, ValidationErrorOut
from app.services.validation import REQUIRED_COLUMNS, mask_account

_SENSITIVE_FIELDS = {"account_number"}


def _mask_if_sensitive(field: str | None, value: str | None) -> str | None:
    if value is not None and field in _SENSITIVE_FIELDS:
        return mask_account(value) or "****"
    return value


def validation_error_out(e: ValidationError, filename: str | None) -> ValidationErrorOut:
    return ValidationErrorOut(
        id=e.id, file_id=e.file_id, filename=filename, scope=e.scope, row_number=e.row_number,
        field_name=e.field_name, original_value=_mask_if_sensitive(e.field_name, e.original_value),
        error_code=e.error_code, error_message=e.error_message, severity=e.severity,
        suggested_value=_mask_if_sensitive(e.field_name, e.suggested_value),
        confidence_score=e.confidence_score, resolution_status=e.resolution_status,
        expected_columns=REQUIRED_COLUMNS if e.scope == "file" and e.error_code == "SCHEMA_MISMATCH" else [],
    )


def correction_out(c: CorrectionSuggestion) -> CorrectionOut:
    return CorrectionOut(
        id=c.id, validation_error_id=c.validation_error_id, file_id=c.file_id, field_name=c.field_name,
        original_value=_mask_if_sensitive(c.field_name, c.original_value),
        suggested_value=_mask_if_sensitive(c.field_name, c.suggested_value) or "",
        confidence_score=c.confidence_score, method=c.method, explanation=c.explanation,
        status=c.status, reviewed_by=c.reviewed_by, reviewed_at=c.reviewed_at,
    )


def anomaly_out(a: Anomaly, filename: str | None) -> AnomalyOut:
    return AnomalyOut(
        id=a.id, file_id=a.file_id, filename=filename, transaction_reference=a.transaction_reference,
        row_number=a.row_number, anomaly_type=a.anomaly_type, severity=a.severity, anomaly_score=a.anomaly_score,
        explanation=a.explanation, recommended_action=a.recommended_action, review_status=a.review_status,
        detected_at=a.detected_at,
    )
