from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_, select

from app.deps import CurrentUser, Pagination, Session, paginate, require
from app.models import (
    Anomaly, BankFile, ProcessingJob, ProcessingLog, ProcessingPrediction, Transaction, User, ValidationError, utcnow,
)
from app.schemas import (
    AnomalyOut, BankFileOut, Paginated, PredictionOut, ProcessingJobOut, ProcessingLogOut, TransactionOut,
    ValidationErrorOut,
)
from app.services.audit import get_setting, record_audit
from app.services.processing import manager
from app.services.realtime import hub
from app.services.serializers import anomaly_out, validation_error_out

router = APIRouter(prefix="/files", tags=["files"])

_SORTABLE = {"uploaded_at", "original_filename", "status", "file_size", "progress_percentage", "completed_at"}


async def _get_file(session, file_id: str) -> BankFile:
    f = await session.get(BankFile, file_id)
    if f is None:
        raise HTTPException(404, "File not found.")
    return f


@router.get("", response_model=Paginated[BankFileOut])
async def list_files(
    session: Session, _: CurrentUser, page: Pagination,
    status: Annotated[str | None, Query(description="Comma-separated statuses")] = None,
    batch_id: str | None = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    sort: Annotated[str, Query(description="Field name; prefix with - for descending")] = "-uploaded_at",
) -> Paginated[BankFileOut]:
    stmt = select(BankFile)
    if status:
        stmt = stmt.where(BankFile.status.in_([s.strip() for s in status.split(",") if s.strip()]))
    if batch_id:
        stmt = stmt.where(BankFile.batch_id == batch_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(BankFile.original_filename.ilike(like), BankFile.id.ilike(like)))
    field = sort.lstrip("-")
    if field not in _SORTABLE:
        raise HTTPException(400, f"Cannot sort by '{field}'. Allowed: {', '.join(sorted(_SORTABLE))}.")
    col = getattr(BankFile, field)
    stmt = stmt.order_by(col.desc() if sort.startswith("-") else col.asc(), BankFile.id)
    items, total = await paginate(session, stmt, page)
    return Paginated[BankFileOut](items=[BankFileOut.model_validate(i) for i in items], total=total,
                                  page=page.page, page_size=page.page_size)


@router.get("/{file_id}", response_model=BankFileOut)
async def get_file(file_id: str, session: Session, _: CurrentUser) -> BankFile:
    return await _get_file(session, file_id)


@router.get("/{file_id}/jobs", response_model=list[ProcessingJobOut])
async def file_jobs(file_id: str, session: Session, _: CurrentUser) -> list[ProcessingJob]:
    await _get_file(session, file_id)
    return list((await session.execute(
        select(ProcessingJob).where(ProcessingJob.file_id == file_id).order_by(ProcessingJob.attempt_number)
    )).scalars())


@router.get("/{file_id}/logs", response_model=list[ProcessingLogOut])
async def file_logs(file_id: str, session: Session, _: CurrentUser) -> list[ProcessingLog]:
    await _get_file(session, file_id)
    return list((await session.execute(
        select(ProcessingLog).where(ProcessingLog.file_id == file_id).order_by(ProcessingLog.created_at).limit(1000)
    )).scalars())


@router.get("/{file_id}/transactions", response_model=Paginated[TransactionOut])
async def file_transactions(
    file_id: str, session: Session, _: CurrentUser, page: Pagination,
    validation_status: Annotated[str | None, Query(pattern="^(valid|rejected)$")] = None,
) -> Paginated[TransactionOut]:
    await _get_file(session, file_id)
    stmt = select(Transaction).where(Transaction.source_file_id == file_id).order_by(Transaction.row_number)
    if validation_status:
        stmt = stmt.where(Transaction.validation_status == validation_status)
    items, total = await paginate(session, stmt, page)
    return Paginated[TransactionOut](items=[TransactionOut.model_validate(i) for i in items], total=total,
                                     page=page.page, page_size=page.page_size)


@router.get("/{file_id}/errors", response_model=Paginated[ValidationErrorOut])
async def file_errors(file_id: str, session: Session, _: CurrentUser, page: Pagination) -> Paginated[ValidationErrorOut]:
    f = await _get_file(session, file_id)
    stmt = select(ValidationError).where(ValidationError.file_id == file_id).order_by(
        ValidationError.scope, ValidationError.row_number, ValidationError.id)
    items, total = await paginate(session, stmt, page)
    return Paginated[ValidationErrorOut](items=[validation_error_out(e, f.original_filename) for e in items],
                                         total=total, page=page.page, page_size=page.page_size)


@router.get("/{file_id}/anomalies", response_model=Paginated[AnomalyOut])
async def file_anomalies(file_id: str, session: Session, _: CurrentUser, page: Pagination) -> Paginated[AnomalyOut]:
    f = await _get_file(session, file_id)
    stmt = select(Anomaly).where(Anomaly.file_id == file_id).order_by(Anomaly.anomaly_score.desc())
    items, total = await paginate(session, stmt, page)
    return Paginated[AnomalyOut](items=[anomaly_out(a, f.original_filename) for a in items], total=total,
                                 page=page.page, page_size=page.page_size)


@router.get("/{file_id}/prediction", response_model=PredictionOut)
async def file_prediction(file_id: str, session: Session, _: CurrentUser) -> PredictionOut:
    await _get_file(session, file_id)
    pred = (await session.execute(
        select(ProcessingPrediction).where(ProcessingPrediction.file_id == file_id)
        .order_by(ProcessingPrediction.predicted_at.desc()).limit(1)
    )).scalar_one_or_none()
    if pred is None:
        raise HTTPException(404, "No prediction exists for this file.")
    return PredictionOut(file_id=file_id, predicted_duration_seconds=pred.predicted_duration_seconds,
                         lower_bound_seconds=pred.lower_bound_seconds, upper_bound_seconds=pred.upper_bound_seconds,
                         model_version=pred.model_version, predicted_at=pred.predicted_at, is_fallback=pred.is_fallback)


@router.post("/{file_id}/retry", response_model=BankFileOut)
async def retry_file(file_id: str, session: Session, user: Annotated[User, require("files:retry")]) -> BankFile:
    f = await _get_file(session, file_id)
    max_retries = int(await get_setting(session, "max_retries"))
    if f.status != "failed" or not f.can_retry or f.retry_count >= max_retries:
        raise HTTPException(409, "This file cannot be retried. Only failed files with retries remaining qualify.")
    f.retry_count += 1
    f.status, f.current_stage, f.progress_percentage, f.can_retry = "queued", "queued", 0.0, False
    record_audit(session, user, "file.retry", "file", f.id, {"attempt": f.retry_count + 1})
    await session.commit()
    await hub.broadcast("file.retry_started", {"file_id": f.id, "attempt_number": f.retry_count + 1})
    await manager.enqueue(f.id)
    return f
