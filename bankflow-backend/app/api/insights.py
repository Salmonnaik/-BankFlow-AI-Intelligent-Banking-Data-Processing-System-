"""Dashboard, analytics, AI model status, audit log and settings."""
from collections import defaultdict
from datetime import timedelta
from typing import Annotated

import numpy as np
from fastapi import APIRouter, Query
from sklearn.linear_model import LinearRegression
from sqlalchemy import func, select

from app.core.config import settings
from app.deps import CurrentUser, Pagination, Session, paginate, require
from app.models import Anomaly, AuditLog, BankFile, SystemSetting, Transaction, User, ValidationError, utcnow
from app.schemas import (
    AuditLogOut, DashboardSummary, DurationPoint, ErrorBreakdown, ModelMetric, ModelStatusOut, Paginated,
    SettingsOut, SettingsUpdate, ThroughputPoint,
)
from app.services.audit import SETTING_DEFAULTS, get_setting, record_audit
from app.services.integration_bridge import get_repo_model_status
from app.services.ml import MIN_SAMPLES_FOR_DURATION_MODEL

router = APIRouter(tags=["insights"])
_DONE = ("completed", "completed_with_warnings")


@router.get("/dashboard/summary", response_model=DashboardSummary)
async def dashboard_summary(session: Session, _: CurrentUser) -> DashboardSummary:
    counts = dict((await session.execute(select(BankFile.status, func.count()).group_by(BankFile.status))).all())
    processed = sum(counts.get(s, 0) for s in _DONE)
    failed = counts.get("failed", 0) + counts.get("quarantined", 0)
    finished = processed + failed
    rejected = (await session.execute(select(func.coalesce(func.sum(BankFile.rejected_record_count), 0)))).scalar_one()
    error_counts = dict((await session.execute(
        select(ValidationError.resolution_status, func.count()).group_by(ValidationError.resolution_status)
    )).all())
    with_anoms = (await session.execute(select(func.count()).where(BankFile.anomaly_count > 0))).scalar_one()
    avg_actual = (await session.execute(
        select(func.avg(BankFile.actual_duration_seconds)).where(BankFile.status.in_(_DONE)))).scalar_one()
    avg_pred = (await session.execute(
        select(func.avg(BankFile.predicted_duration_seconds)).where(BankFile.status.in_(_DONE)))).scalar_one()
    return DashboardSummary(
        files_processed=processed,
        files_processing=sum(counts.get(s, 0) for s in ("processing", "validating", "loading")),
        files_queued=counts.get("queued", 0),
        files_failed=failed,
        success_rate=round(processed / finished * 100, 1) if finished else None,
        rejected_records=int(rejected or 0),
        open_errors=int(error_counts.get("open", 0) + error_counts.get("suggested", 0)),
        resolved_errors=int(error_counts.get("resolved", 0)),
        rejected_errors=int(error_counts.get("rejected", 0)),
        files_with_anomalies=with_anoms,
        avg_processing_seconds=round(avg_actual, 3) if avg_actual is not None else None,
        avg_predicted_seconds=round(avg_pred, 3) if avg_pred is not None else None,
        generated_at=utcnow(),
    )


@router.get("/analytics/throughput", response_model=list[ThroughputPoint])
async def throughput(session: Session, _: CurrentUser, days: Annotated[int, Query(ge=1, le=90)] = 7) -> list[ThroughputPoint]:
    since = utcnow() - timedelta(days=days - 1)
    since = since.replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (await session.execute(
        select(BankFile.completed_at, BankFile.status, BankFile.total_records)
        .where(BankFile.completed_at.is_not(None), BankFile.completed_at >= since)
    )).all()
    buckets: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for completed_at, status, total in rows:
        b = buckets[completed_at.date().isoformat()]
        if status in _DONE:
            b[0] += 1
            b[2] += total or 0
        else:
            b[1] += 1
    return [
        ThroughputPoint(date=(since + timedelta(days=i)).date().isoformat(),
                        files_completed=buckets[(since + timedelta(days=i)).date().isoformat()][0],
                        files_failed=buckets[(since + timedelta(days=i)).date().isoformat()][1],
                        records_processed=buckets[(since + timedelta(days=i)).date().isoformat()][2])
        for i in range(days)
    ]


@router.get("/analytics/durations", response_model=list[DurationPoint])
async def durations(session: Session, _: CurrentUser, limit: Annotated[int, Query(ge=1, le=200)] = 30) -> list[DurationPoint]:
    rows = (await session.execute(
        select(BankFile).where(BankFile.status.in_(_DONE), BankFile.actual_duration_seconds.is_not(None))
        .order_by(BankFile.completed_at.desc()).limit(limit)
    )).scalars().all()
    return [DurationPoint(file_id=f.id, filename=f.original_filename, completed_at=f.completed_at,
                          predicted_seconds=f.predicted_duration_seconds, actual_seconds=f.actual_duration_seconds)
            for f in reversed(rows)]


@router.get("/analytics/errors", response_model=ErrorBreakdown)
async def error_breakdown(session: Session, _: CurrentUser) -> ErrorBreakdown:
    by_code = (await session.execute(
        select(ValidationError.error_code, func.count().label("n")).group_by(ValidationError.error_code)
        .order_by(func.count().desc()).limit(25))).all()
    by_sev = (await session.execute(
        select(ValidationError.severity, func.count()).group_by(ValidationError.severity))).all()
    return ErrorBreakdown(by_code=[{"error_code": c, "count": n} for c, n in by_code],
                          by_severity=[{"severity": s, "count": n} for s, n in by_sev])


# ---------------------------------------------------------------- AI model status
@router.get("/ai/models", response_model=list[ModelStatusOut])
async def model_status(session: Session, _: CurrentUser) -> list[ModelStatusOut]:
    hist = (await session.execute(
        select(BankFile.file_size, BankFile.file_type, BankFile.actual_duration_seconds, BankFile.completed_at)
        .where(BankFile.status.in_(_DONE), BankFile.actual_duration_seconds.is_not(None))
    )).all()
    n = len(hist)
    repo_status = get_repo_model_status()
    if n >= MIN_SAMPLES_FOR_DURATION_MODEL:
        X = np.array([[s / 1048576, 1.0 if t == "excel" else 0.0] for s, t, _, _ in hist])
        y = np.array([d for _, _, d, _ in hist])
        model = LinearRegression().fit(X, y)
        pred = model.predict(X)
        ss_res, ss_tot = float(((y - pred) ** 2).sum()), float(((y - y.mean()) ** 2).sum())
        base_msg = "Metrics are measured on the training data, not held-out data."
        repo_msg = " Repo-root duration regressor artifact is available." if repo_status.get("processing_time", {}).get("available") else ""
        processing = ModelStatusOut(
            model_name="processing_time", status="trained", version=f"linear-regression-n{n}",
            trained_at=max(c for *_, c in hist), training_samples=n,
            metrics=[ModelMetric(name="in_sample_mae_seconds", value=round(float(np.abs(y - pred).mean()), 4)),
                     ModelMetric(name="in_sample_r2", value=round(1 - ss_res / ss_tot, 4) if ss_tot else 0.0)],
            message=base_msg + repo_msg,
        )
    else:
        base_msg = f"Needs {MIN_SAMPLES_FOR_DURATION_MODEL - n} more completed file(s) to train. Estimates use a size-based heuristic until then."
        repo_msg = " Repo-root duration regressor artifact is available." if repo_status.get("processing_time", {}).get("available") else ""
        processing = ModelStatusOut(
            model_name="processing_time", status="insufficient_data", version="heuristic-v1", trained_at=None,
            training_samples=n, metrics=[],
            message=base_msg + repo_msg,
        )

    analysed = (await session.execute(select(func.count()).select_from(Transaction).where(Transaction.validation_status == "valid"))).scalar_one()
    flagged = (await session.execute(select(func.count()).select_from(Anomaly))).scalar_one()
    dismissed = (await session.execute(select(func.count()).select_from(Anomaly).where(Anomaly.review_status == "dismissed"))).scalar_one()
    reviewed = (await session.execute(select(func.count()).select_from(Anomaly).where(Anomaly.review_status != "pending"))).scalar_one()
    anomaly = ModelStatusOut(
        model_name="anomaly_detection", status="trained" if analysed else "insufficient_data", version="isolation-forest-v1",
        trained_at=None, training_samples=analysed,
        metrics=[ModelMetric(name="anomalies_flagged", value=float(flagged)),
                 ModelMetric(name="reviewer_dismissal_rate", value=round(dismissed / reviewed, 4) if reviewed else 0.0)],
        message="Unsupervised: fitted per file on that file's own records. Files under 30 valid rows use a robust z-score instead. "
                "The dismissal rate is a proxy for false positives, not a measured accuracy.",
    )
    failure = ModelStatusOut(
        model_name="failure_prediction", status="unavailable", version=None, trained_at=None, training_samples=0,
        metrics=[], message="Failure prediction is not implemented in this release.",
    )
    return [processing, anomaly, failure]


# ---------------------------------------------------------------- audit & settings
@router.get("/audit-logs", response_model=Paginated[AuditLogOut])
async def audit_logs(
    session: Session, _: Annotated[User, require("audit:view")], page: Pagination,
    action: str | None = None, entity_type: str | None = None, entity_id: str | None = None,
    user_email: str | None = None,
) -> Paginated[AuditLogOut]:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if user_email:
        stmt = stmt.where(AuditLog.user_email == user_email.lower())
    items, total = await paginate(session, stmt.order_by(AuditLog.created_at.desc(), AuditLog.id), page)
    return Paginated[AuditLogOut](items=[AuditLogOut.model_validate(i) for i in items], total=total,
                                  page=page.page, page_size=page.page_size)


async def _settings_out(session) -> SettingsOut:
    return SettingsOut(
        max_retries=int(await get_setting(session, "max_retries")),
        anomaly_contamination=float(await get_setting(session, "anomaly_contamination")),
        max_file_size_mb=settings.max_file_size_mb, max_files_per_batch=settings.max_files_per_batch,
        worker_concurrency=settings.worker_concurrency,
    )


@router.get("/settings", response_model=SettingsOut)
async def read_settings(session: Session, _: CurrentUser) -> SettingsOut:
    return await _settings_out(session)


@router.put("/settings", response_model=SettingsOut)
async def update_settings(body: SettingsUpdate, session: Session, user: Annotated[User, require("settings:manage")]) -> SettingsOut:
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        assert key in SETTING_DEFAULTS
        row = await session.get(SystemSetting, key)
        if row is None:
            session.add(SystemSetting(key=key, value=value, updated_by=user.email))
        else:
            row.value, row.updated_by = value, user.email
    if changes:
        record_audit(session, user, "settings.updated", "settings", None, changes)
    await session.commit()
    return await _settings_out(session)
