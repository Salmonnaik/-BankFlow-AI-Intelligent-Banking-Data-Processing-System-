"""Validation reports, the Resolution Centre (corrections) and anomaly review."""
import csv
import io
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.deps import CurrentUser, Pagination, Session, paginate, require
from app.models import (
    Anomaly, AuditLog, BankFile, CorrectionSuggestion, ProcessingJob, Transaction, User, ValidationError, utcnow,
)
from app.schemas import (
    AnomalyOut, AnomalyReview, CorrectionEdit, CorrectionJobOut, CorrectionOut, CorrectionValidationOut,
    GeminiAnalysisOut, Paginated, ValidationErrorOut,
)
from app.services.audit import record_audit
from app.services.correction_jobs import schedule_correction_job
from app.services.corrections import approve_correction, reject_correction, validate_correction_value
from app.services.gemini import generate_gemini_error_analysis
from app.services.serializers import anomaly_out, correction_out, validation_error_out
from app.services.validation import mask_account

router = APIRouter(tags=["review"])

_SEVERITIES = "^(low|medium|high|critical)$"


async def _filenames(session, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    rows = await session.execute(select(BankFile.id, BankFile.original_filename).where(BankFile.id.in_(ids)))
    return {i: n for i, n in rows}


def _error_filters(stmt, file_id, severity, scope, resolution_status, error_code):
    if file_id:
        stmt = stmt.where(ValidationError.file_id == file_id)
    if severity:
        stmt = stmt.where(ValidationError.severity == severity)
    if scope:
        stmt = stmt.where(ValidationError.scope == scope)
    if resolution_status:
        stmt = stmt.where(ValidationError.resolution_status == resolution_status)
    if error_code:
        stmt = stmt.where(ValidationError.error_code == error_code)
    return stmt


@router.post("/validation/errors/{error_id}/gemini-analysis", response_model=GeminiAnalysisOut)
async def gemini_analysis_for_error(
    error_id: str,
    session: Session,
    user: CurrentUser,
) -> GeminiAnalysisOut:
    error = await session.get(ValidationError, error_id)
    if error is None:
        raise HTTPException(404, "Validation error not found.")
    file = await session.get(BankFile, error.file_id)
    result = await generate_gemini_error_analysis(error, file.file_type if file else None)
    return GeminiAnalysisOut.model_validate(result.model_dump())


@router.get("/validation/errors", response_model=Paginated[ValidationErrorOut])
async def list_validation_errors(
    session: Session, _: CurrentUser, page: Pagination,
    file_id: str | None = None,
    severity: Annotated[str | None, Query(pattern=_SEVERITIES)] = None,
    scope: Annotated[str | None, Query(pattern="^(file|record)$")] = None,
    resolution_status: Annotated[str | None, Query(pattern="^(open|suggested|approved|rejected|resolved)$")] = None,
    error_code: str | None = None,
) -> Paginated[ValidationErrorOut]:
    stmt = _error_filters(select(ValidationError), file_id, severity, scope, resolution_status, error_code)
    stmt = stmt.order_by(ValidationError.created_at.desc(), ValidationError.row_number, ValidationError.id)
    items, total = await paginate(session, stmt, page)
    names = await _filenames(session, {e.file_id for e in items})
    return Paginated[ValidationErrorOut](items=[validation_error_out(e, names.get(e.file_id)) for e in items],
                                         total=total, page=page.page, page_size=page.page_size)


def _csv_safe(value) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text  # block spreadsheet formula injection


@router.get("/validation/errors/export")
async def export_validation_errors(
    session: Session, user: Annotated[object, require("files:export")],
    file_id: str | None = None,
    severity: Annotated[str | None, Query(pattern=_SEVERITIES)] = None,
    scope: Annotated[str | None, Query(pattern="^(file|record)$")] = None,
    resolution_status: Annotated[str | None, Query(pattern="^(open|suggested|approved|rejected|resolved)$")] = None,
) -> StreamingResponse:
    stmt = _error_filters(select(ValidationError), file_id, severity, scope, resolution_status, None)
    errors = (await session.execute(stmt.order_by(ValidationError.file_id, ValidationError.row_number).limit(50_000))).scalars().all()
    names = await _filenames(session, {e.file_id for e in errors})
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["file", "scope", "row_number", "field", "original_value", "error_code", "message",
                     "severity", "suggested_value", "confidence", "resolution_status"])
    for e in errors:
        out = validation_error_out(e, names.get(e.file_id))
        writer.writerow([_csv_safe(v) for v in (
            out.filename, out.scope, out.row_number, out.field_name, out.original_value, out.error_code,
            out.error_message, out.severity, out.suggested_value, out.confidence_score, out.resolution_status)])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="validation-errors.csv"'})


@router.get("/validation/errors/{error_id}", response_model=ValidationErrorOut)
async def get_validation_error(error_id: str, session: Session, _: CurrentUser) -> ValidationErrorOut:
    error = await session.get(ValidationError, error_id)
    if error is None:
        raise HTTPException(404, "Validation error not found.")
    file = await session.get(BankFile, error.file_id)
    output = validation_error_out(error, file.original_filename if file else None)
    if error.scope == "record" and error.row_number is not None:
        output.record_id = (await session.execute(
            select(Transaction.id).where(
                Transaction.source_file_id == error.file_id,
                Transaction.row_number == error.row_number,
            )
        )).scalar_one_or_none()
    return output


# ---------------------------------------------------------------- corrections
@router.get("/corrections", response_model=Paginated[CorrectionOut])
async def list_corrections(
    session: Session, _: CurrentUser, page: Pagination,
    status: Annotated[str | None, Query(pattern="^(pending|approved|rejected)$")] = None,
    file_id: str | None = None,
    min_confidence: Annotated[float | None, Query(ge=0, le=1)] = None,
) -> Paginated[CorrectionOut]:
    stmt = select(CorrectionSuggestion)
    if status:
        stmt = stmt.where(CorrectionSuggestion.status == status)
    if file_id:
        stmt = stmt.where(CorrectionSuggestion.file_id == file_id)
    if min_confidence is not None:
        stmt = stmt.where(CorrectionSuggestion.confidence_score >= min_confidence)
    stmt = stmt.order_by(CorrectionSuggestion.confidence_score.desc(), CorrectionSuggestion.id)
    items, total = await paginate(session, stmt, page)
    return Paginated[CorrectionOut](items=[correction_out(c) for c in items], total=total,
                                    page=page.page, page_size=page.page_size)


async def _get_correction(session, correction_id: str) -> CorrectionSuggestion:
    c = await session.get(CorrectionSuggestion, correction_id)
    if c is None:
        raise HTTPException(404, "Correction not found.")
    return c


async def _correction_job_out(session, job: ProcessingJob) -> CorrectionJobOut:
    file = await session.get(BankFile, job.file_id)
    correction = await session.get(CorrectionSuggestion, job.task_id)
    if file is None or correction is None:
        raise HTTPException(404, "Correction job details are no longer available.")
    validation_result = "pending"
    if job.current_stage in {"anomaly_analysis", "analysis_failed", "completed"} or correction.status == "approved":
        validation_result = "passed"
    elif job.current_stage == "validation_failed":
        validation_result = "failed"
    anomaly_result = "completed" if job.status == "completed" else (
        "failed" if job.current_stage == "analysis_failed" else "pending"
    )
    return CorrectionJobOut(
        id=job.id, file_id=job.file_id, task_id=job.task_id, attempt_number=job.attempt_number,
        status=job.status, progress_percentage=job.progress_percentage, current_stage=job.current_stage,
        started_at=job.started_at, completed_at=job.completed_at, error_message=job.error_message,
        correction_id=correction.id, validation_error_id=correction.validation_error_id,
        validation_result=validation_result,
        anomaly_analysis_result=anomaly_result, valid_record_count=file.valid_record_count,
        rejected_record_count=file.rejected_record_count, anomaly_count=file.anomaly_count,
    )


@router.post("/validation/errors/{error_id}/correction/validate", response_model=CorrectionValidationOut)
async def validate_error_correction(
    error_id: str, body: CorrectionEdit, session: Session,
    user: Annotated[User, require("corrections:review")],
) -> CorrectionValidationOut:
    error = await session.get(ValidationError, error_id)
    if error is None:
        raise HTTPException(404, "Validation error not found.")
    if error.resolution_status in {"resolved", "rejected"}:
        raise HTTPException(409, f"This validation error is already {error.resolution_status}.")
    valid, message = await validate_correction_value(session, error, error.field_name or "", body.value)
    return CorrectionValidationOut(valid=valid, message=message)


@router.post("/validation/errors/{error_id}/correction/submit", response_model=CorrectionJobOut, status_code=202)
async def submit_error_correction(
    error_id: str, body: CorrectionEdit, session: Session,
    user: Annotated[User, require("corrections:review")],
) -> CorrectionJobOut:
    error = await session.get(ValidationError, error_id)
    if error is None:
        raise HTTPException(404, "Validation error not found.")
    if body.file_id is not None and body.file_id != error.file_id:
        raise HTTPException(409, "The correction file ID does not match the selected validation error.")
    if body.field_name is not None and body.field_name != error.field_name:
        raise HTTPException(409, "The correction field does not match the selected validation error.")
    if error.scope != "record" or error.row_number is None or not error.field_name:
        raise HTTPException(409, "File-level issues require uploading a corrected file; a cell correction cannot resolve them.")

    record = (await session.execute(
        select(Transaction).where(
            Transaction.source_file_id == error.file_id,
            Transaction.row_number == error.row_number,
        )
    )).scalar_one_or_none()
    if record is None:
        raise HTTPException(409, "The transaction this correction refers to no longer exists.")
    if body.record_id is not None and body.record_id != record.id:
        raise HTTPException(409, "The correction record ID does not match the selected validation error.")
    if error.error_code == "FUTURE_TIMESTAMP":
        if not body.file_id or not body.record_id or not body.field_name or not body.timezone:
            raise HTTPException(422, "Future-timestamp corrections require file, record, field, and timezone context.")
        if error.field_name != "transaction_timestamp":
            raise HTTPException(409, "The selected error is not a transaction timestamp issue.")
        try:
            ZoneInfo(body.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(422, "Choose a valid timezone for the corrected timestamp.") from None
        if not body.reason or not body.reason.strip():
            raise HTTPException(422, "A correction reason is required for timestamp changes.")

    correction = (await session.execute(
        select(CorrectionSuggestion).where(CorrectionSuggestion.validation_error_id == error.id)
        .order_by(CorrectionSuggestion.id).limit(1)
    )).scalar_one_or_none()
    if correction is None:
        correction = CorrectionSuggestion(
            validation_error_id=error.id, file_id=error.file_id, field_name=error.field_name,
            original_value=error.original_value, suggested_value=body.value, confidence_score=1.0,
            method="manual", explanation="Human-submitted correction; pending deterministic validation.",
        )
        session.add(correction)
        await session.flush()

    jobs = (await session.execute(
        select(ProcessingJob).where(ProcessingJob.task_id == correction.id)
        .order_by(ProcessingJob.attempt_number.desc())
    )).scalars().all()
    latest = jobs[0] if jobs else None
    if error.resolution_status == "resolved":
        if correction.status == "approved" and correction.suggested_value == body.value and latest is not None:
            return await _correction_job_out(session, latest)
        raise HTTPException(409, "This validation error has already been resolved.")
    if error.resolution_status == "rejected":
        raise HTTPException(409, "This validation error was rejected.")
    if latest and latest.status in {"queued", "processing"}:
        if correction.suggested_value != body.value:
            raise HTTPException(409, "This correction is already being processed.")
        return await _correction_job_out(session, latest)
    if correction.status == "approved":
        if latest and correction.suggested_value == body.value:
            return await _correction_job_out(session, latest)
        raise HTTPException(409, "This correction has already been approved.")
    if correction.status != "pending":
        raise HTTPException(409, f"This correction was already {correction.status}.")

    resubmission = latest is not None
    correction.suggested_value = body.value
    correction.method = "manual"
    correction.explanation = "Human-submitted correction; pending deterministic validation."
    error.suggested_value = body.value
    attempt = (await session.execute(
        select(func.count()).select_from(ProcessingJob).where(ProcessingJob.task_id == correction.id)
    )).scalar_one() + 1
    job = ProcessingJob(
        file_id=error.file_id, task_id=correction.id, attempt_number=attempt,
        status="queued", progress_percentage=0.0, current_stage="correction_submitted",
    )
    session.add(job)
    record_audit(session, user, "correction.resubmitted" if resubmission else "correction.submitted",
                 "correction", correction.id, {
                     "file_id": error.file_id, "row_number": error.row_number, "field": error.field_name,
                     "record_id": record.id, "timezone": body.timezone,
                     "submitted_value": mask_account(body.value) if error.field_name == "account_number" else body.value,
                     "reason": body.reason.strip() if body.reason and body.reason.strip() else None,
                     "job_attempt": attempt,
                 })
    await session.flush()
    job_id = job.id
    await session.commit()
    schedule_correction_job(job_id)
    return await _correction_job_out(session, job)


@router.get("/correction-jobs/{job_id}", response_model=CorrectionJobOut)
async def get_correction_job(job_id: str, session: Session, _: CurrentUser) -> CorrectionJobOut:
    job = await session.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(404, "Correction job not found.")
    return await _correction_job_out(session, job)


@router.post("/correction-jobs/{job_id}/retry", response_model=CorrectionJobOut, status_code=202)
async def retry_correction_job(
    job_id: str, session: Session, user: Annotated[User, require("corrections:review")],
) -> CorrectionJobOut:
    previous = await session.get(ProcessingJob, job_id)
    if previous is None:
        raise HTTPException(404, "Correction job not found.")
    correction = await session.get(CorrectionSuggestion, previous.task_id)
    if previous.status != "failed" or previous.current_stage != "analysis_failed" or correction is None:
        raise HTTPException(409, "Only a saved correction whose anomaly analysis failed can be retried here.")
    attempt = (await session.execute(
        select(func.count()).select_from(ProcessingJob).where(ProcessingJob.task_id == correction.id)
    )).scalar_one() + 1
    job = ProcessingJob(
        file_id=previous.file_id, task_id=correction.id, attempt_number=attempt,
        status="queued", progress_percentage=0.0, current_stage="correction_submitted",
    )
    session.add(job)
    record_audit(session, user, "correction.reprocessed", "correction", correction.id,
                 {"file_id": previous.file_id, "job_attempt": attempt})
    await session.flush()
    job_id = job.id
    await session.commit()
    schedule_correction_job(job_id)
    return await _correction_job_out(session, job)


@router.post("/corrections/{correction_id}/approve", response_model=CorrectionOut)
async def approve(correction_id: str, session: Session, user: Annotated[User, require("corrections:review")],
                  body: CorrectionEdit | None = None) -> CorrectionOut:
    """Approve as suggested, or send {"value": "..."} to approve an edited value."""
    c = await _get_correction(session, correction_id)
    return correction_out(await approve_correction(session, c, user, body.value if body else None))


@router.post("/corrections/{correction_id}/reject", response_model=CorrectionOut)
async def reject(correction_id: str, session: Session, user: Annotated[User, require("corrections:review")]) -> CorrectionOut:
    c = await _get_correction(session, correction_id)
    return correction_out(await reject_correction(session, c, user))


# ---------------------------------------------------------------- anomalies
@router.get("/anomalies", response_model=Paginated[AnomalyOut])
async def list_anomalies(
    session: Session, _: CurrentUser, page: Pagination,
    file_id: str | None = None,
    severity: Annotated[str | None, Query(pattern=_SEVERITIES)] = None,
    review_status: Annotated[str | None, Query(pattern="^(pending|reviewed|dismissed|escalated)$")] = None,
) -> Paginated[AnomalyOut]:
    stmt = select(Anomaly)
    if file_id:
        stmt = stmt.where(Anomaly.file_id == file_id)
    if severity:
        stmt = stmt.where(Anomaly.severity == severity)
    if review_status:
        stmt = stmt.where(Anomaly.review_status == review_status)
    items, total = await paginate(session, stmt.order_by(Anomaly.detected_at.desc(), Anomaly.anomaly_score.desc()), page)
    names = await _filenames(session, {a.file_id for a in items})
    return Paginated[AnomalyOut](items=[anomaly_out(a, names.get(a.file_id)) for a in items], total=total,
                                 page=page.page, page_size=page.page_size)


@router.patch("/anomalies/{anomaly_id}", response_model=AnomalyOut)
async def review_anomaly(anomaly_id: str, body: AnomalyReview, session: Session,
                         user: Annotated[User, require("corrections:review")]) -> AnomalyOut:
    a = await session.get(Anomaly, anomaly_id)
    if a is None:
        raise HTTPException(404, "Anomaly not found.")
    previous = a.review_status
    a.review_status = body.review_status
    record_audit(session, user, "anomaly.reviewed", "anomaly", a.id,
                 {"from": previous, "to": body.review_status, "file_id": a.file_id})
    await session.commit()
    f = await session.get(BankFile, a.file_id)
    return anomaly_out(a, f.original_filename if f else None)
