"""Validation reports, the Resolution Centre (corrections) and anomaly review."""
import csv
import io
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.deps import CurrentUser, Pagination, Session, paginate, require
from app.models import Anomaly, BankFile, CorrectionSuggestion, User, ValidationError
from app.schemas import (
    AnomalyOut, AnomalyReview, CorrectionEdit, CorrectionOut, Paginated, ValidationErrorOut,
)
from app.services.audit import record_audit
from app.services.corrections import approve_correction, reject_correction
from app.services.serializers import anomaly_out, correction_out, validation_error_out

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
