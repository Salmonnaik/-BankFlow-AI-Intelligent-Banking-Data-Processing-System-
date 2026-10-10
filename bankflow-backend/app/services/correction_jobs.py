"""Durable, in-process correction jobs using the existing processing_jobs table."""
from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import delete, select

from app.core.db import SessionLocal
from app.models import Anomaly, AuditLog, BankFile, CorrectionSuggestion, ProcessingJob, Transaction, User, utcnow
from app.services import ml
from app.services.audit import get_setting
from app.services.corrections import approve_correction
from app.services.realtime import hub
from app.services.validation import parse_timestamp

_tasks: dict[str, asyncio.Task] = {}


async def _set_job(job_id: str, status: str, progress: float, stage: str, error: str | None = None) -> None:
    async with SessionLocal() as session:
        job = await session.get(ProcessingJob, job_id)
        if job is None:
            return
        job.status = status
        job.progress_percentage = progress
        job.current_stage = stage
        job.error_message = error
        if status == "processing" and job.started_at is None:
            job.started_at = utcnow()
        if status in {"completed", "failed"}:
            job.completed_at = utcnow()
        await session.commit()
        payload = {
            "job_id": job.id, "correction_id": job.task_id, "file_id": job.file_id,
            "status": job.status, "progress_percentage": job.progress_percentage,
            "current_stage": job.current_stage, "error_message": job.error_message,
        }
    await hub.broadcast("correction.job.progress", payload)
    if status in {"completed", "failed"}:
        await hub.broadcast(f"correction.job.{status}", payload)


async def _rebuild_anomalies(file_id: str) -> None:
    async with SessionLocal() as session:
        file = await session.get(BankFile, file_id)
        if file is None:
            raise RuntimeError("The source file no longer exists.")
        transactions = (await session.execute(
            select(Transaction).where(Transaction.source_file_id == file_id).order_by(Transaction.row_number)
        )).scalars().all()
        rows = []
        for transaction in transactions:
            if transaction.validation_status != "valid":
                continue
            try:
                amount = Decimal(transaction.amount)
                timestamp, _, _ = parse_timestamp(transaction.transaction_timestamp)
            except (InvalidOperation, ValueError):
                continue
            if not amount.is_finite() or amount <= 0 or timestamp is None:
                continue
            raw = transaction.raw_data or {}
            rows.append(ml.TxRow(
                row_number=transaction.row_number,
                transaction_id=transaction.transaction_id,
                account=str(raw.get("account_number") or transaction.account_reference),
                amount=amount,
                timestamp=timestamp,
                transaction_type=transaction.transaction_type,
            ))

        contamination = float(await get_setting(session, "anomaly_contamination"))
        anomaly_results, _ = await asyncio.to_thread(ml.detect_anomalies, rows, contamination)
        await session.execute(delete(Anomaly).where(Anomaly.file_id == file_id))
        for result in anomaly_results:
            session.add(Anomaly(
                file_id=file_id,
                transaction_reference=result.transaction_id,
                row_number=result.row_number,
                anomaly_type=result.anomaly_type,
                severity=result.severity,
                anomaly_score=round(result.score, 4),
                explanation=result.explanation,
                recommended_action=result.recommended_action,
            ))
        file.anomaly_count = len(anomaly_results)
        if file.rejected_record_count or file.anomaly_count:
            file.status = "completed_with_warnings"
            file.error_summary = (
                f"{file.rejected_record_count} rejected record(s), {file.anomaly_count} anomaly(ies) flagged."
            )
        else:
            file.status = "completed"
            file.error_summary = None
        await session.commit()


async def _run_job(job_id: str) -> None:
    async with SessionLocal() as session:
        job = await session.get(ProcessingJob, job_id)
        if job is None:
            return
        persistent_job_id = job.id
        file_id = job.file_id
        correction = await session.get(CorrectionSuggestion, job.task_id)
        if correction is None:
            await _set_job(persistent_job_id, "failed", job.progress_percentage, "validation_failed", "Correction not found.")
            return

        if correction.status == "pending":
            submission = (await session.execute(
                select(AuditLog).where(
                    AuditLog.entity_type == "correction",
                    AuditLog.entity_id == correction.id,
                    AuditLog.action.in_(("correction.submitted", "correction.resubmitted")),
                ).order_by(AuditLog.created_at.desc()).limit(1)
            )).scalar_one_or_none()
            user = await session.get(User, submission.user_id) if submission and submission.user_id else None
            if user is None:
                await _set_job(persistent_job_id, "failed", 0.0, "validation_failed", "Submitting reviewer is unavailable.")
                return
            await _set_job(persistent_job_id, "processing", 15.0, "deterministic_validation")
            await _set_job(persistent_job_id, "processing", 45.0, "saving_correction")
            try:
                await approve_correction(session, correction, user)
            except HTTPException as exc:
                await session.rollback()
                await _set_job(persistent_job_id, "failed", 45.0, "validation_failed", str(exc.detail))
                return
            except Exception as exc:
                await session.rollback()
                await _set_job(
                    persistent_job_id, "failed", 45.0, "validation_failed",
                    f"Correction validation failed ({type(exc).__name__}).",
                )
                return
        elif correction.status != "approved":
            await _set_job(persistent_job_id, "failed", job.progress_percentage, "validation_failed",
                           f"Correction is {correction.status} and cannot be processed.")
            return

        await _set_job(persistent_job_id, "processing", 70.0, "anomaly_analysis")
        try:
            await _rebuild_anomalies(file_id)
        except Exception as exc:
            await _set_job(
                persistent_job_id, "failed", 70.0, "analysis_failed",
                f"Anomaly analysis failed ({type(exc).__name__}); the saved correction remains applied.",
            )
            return

        await _set_job(persistent_job_id, "completed", 100.0, "completed")


async def _run_job_safely(job_id: str) -> None:
    try:
        await _run_job(job_id)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        await _set_job(
            job_id, "failed", 0.0, "processing_failed",
            f"Correction processing failed ({type(exc).__name__}).",
        )


def schedule_correction_job(job_id: str) -> None:
    task = _tasks.get(job_id)
    if task is not None and not task.done():
        return
    task = asyncio.create_task(_run_job_safely(job_id), name=f"bankflow-correction-{job_id}")
    _tasks[job_id] = task
    task.add_done_callback(lambda finished, key=job_id: _tasks.pop(key, None) if _tasks.get(key) is finished else None)


async def resume_correction_jobs() -> None:
    async with SessionLocal() as session:
        jobs = (await session.execute(
            select(ProcessingJob.id).join(CorrectionSuggestion, CorrectionSuggestion.id == ProcessingJob.task_id)
            .where(ProcessingJob.status.in_(("queued", "processing")))
        )).scalars().all()
    for job_id in jobs:
        schedule_correction_job(job_id)