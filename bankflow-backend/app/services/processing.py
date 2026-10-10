"""Concurrent file-processing pipeline.

An in-process pool of `worker_concurrency` asyncio workers pulls file ids from a queue, so several files
(e.g. a five-file batch) are processed at the same time. CPU-heavy steps (parse, validate, ML) run in threads.

Scaling note: this is deliberately dependency-free. For multi-machine deployments, replace `enqueue` and
`_worker` with Celery/Arq/RQ tasks calling `process_file`; the pipeline function itself is queue-agnostic.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import (
    Anomaly, BankFile, Batch, CorrectionSuggestion, ProcessingJob, ProcessingLog, Transaction, ValidationError, utcnow,
)
from app.services import ml
from app.services.audit import get_setting, record_audit
from app.services.parsing import ParseError, parse_file
from app.services.realtime import hub
from app.services.validation import RowResult, map_columns, validate_row

log = logging.getLogger("bankflow.processing")

# stage -> progress percentage reached when the stage *starts*
STAGE_PROGRESS = {
    "parsing": 10, "schema_validation": 25, "record_validation": 40,
    "anomaly_detection": 65, "loading": 80, "finalizing": 95,
}
INSERT_CHUNK = 1000


class _Fail(Exception):
    def __init__(self, message: str, *, status: str = "failed", code: str = "PROCESSING_ERROR", retryable: bool = True):
        super().__init__(message)
        self.status, self.code, self.retryable = status, code, retryable


class ProcessingManager:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._workers: list[asyncio.Task] = []
        self.active: set[str] = set()

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    async def start(self, concurrency: int) -> None:
        # Crash recovery: anything left mid-flight by a previous run goes back in the queue
        async with SessionLocal() as s:
            ids = (await s.execute(
                select(BankFile.id).where(BankFile.status.in_(["queued", "processing", "validating", "loading"]))
                .order_by(BankFile.uploaded_at)
            )).scalars().all()
        for file_id in ids:
            self._queue.put_nowait(file_id)
        self._workers = [asyncio.create_task(self._worker(i), name=f"bankflow-worker-{i}") for i in range(concurrency)]
        log.info("Started %d processing workers (%d files recovered)", concurrency, len(ids))

    async def stop(self) -> None:
        for task in self._workers:
            task.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    async def enqueue(self, file_id: str) -> None:
        await self._queue.put(file_id)

    async def _worker(self, index: int) -> None:
        while True:
            file_id = await self._queue.get()
            self.active.add(file_id)
            try:
                await process_file(file_id)
            except asyncio.CancelledError:
                raise
            except Exception:  # process_file handles its own errors; this is the last line of defence
                log.exception("Unhandled error processing file %s", file_id)
            finally:
                self.active.discard(file_id)
                self._queue.task_done()


manager = ProcessingManager()


async def _log(session: AsyncSession, file_id: str, stage: str | None, message: str, level: str = "info") -> None:
    session.add(ProcessingLog(file_id=file_id, stage=stage, level=level, message=message))


async def _advance(session: AsyncSession, f: BankFile, job: ProcessingJob, stage: str, status: str | None = None) -> None:
    f.current_stage = stage
    f.progress_percentage = float(STAGE_PROGRESS.get(stage, f.progress_percentage))
    if status:
        f.status = status
    job.current_stage, job.progress_percentage, job.status = f.current_stage, f.progress_percentage, f.status
    await _log(session, f.id, stage, f"Stage started: {stage.replace('_', ' ')}")
    await session.commit()
    await hub.broadcast("file.progress", {
        "file_id": f.id, "batch_id": f.batch_id, "status": f.status,
        "progress_percentage": f.progress_percentage, "current_stage": f.current_stage,
    })
    if settings.stage_delay_seconds:
        await asyncio.sleep(settings.stage_delay_seconds)


async def _refresh_batch_status(session: AsyncSession, batch_id: str) -> None:
    batch = await session.get(Batch, batch_id)
    if batch is None:
        return
    statuses = (await session.execute(select(BankFile.status).where(BankFile.batch_id == batch_id))).scalars().all()
    active = {"queued", "processing", "validating", "loading"}
    if any(s in active for s in statuses):
        batch.status = "processing"
    elif all(s in {"failed", "quarantined"} for s in statuses):
        batch.status = "failed"
    elif any(s in {"failed", "quarantined"} for s in statuses):
        batch.status = "completed_with_errors"
    else:
        batch.status = "completed"


async def _fail(session: AsyncSession, f: BankFile, job: ProcessingJob, exc: _Fail) -> None:
    await session.rollback()
    f = await session.get(BankFile, f.id)  # reload after rollback
    job = await session.get(ProcessingJob, job.id)
    now = utcnow()
    max_retries = int(await get_setting(session, "max_retries"))
    f.status, f.error_summary, f.completed_at = exc.status, str(exc), now
    f.actual_duration_seconds = (now - f.started_at).total_seconds() if f.started_at else None
    f.can_retry = exc.retryable and exc.status == "failed" and f.retry_count < max_retries
    job.status, job.error_message, job.completed_at = exc.status, str(exc), now
    session.add(ValidationError(
        file_id=f.id, scope="file", error_code=exc.code, error_message=str(exc),
        severity="critical", resolution_status="open",
    ))
    await _log(session, f.id, f.current_stage, str(exc), "error")
    await _refresh_batch_status(session, f.batch_id)
    record_audit(session, None, f"file.{exc.status}", "file", f.id, {"error": str(exc)})
    await session.commit()
    await hub.broadcast("file.failed", {"file_id": f.id, "batch_id": f.batch_id, "error_message": str(exc)})


async def process_file(file_id: str) -> None:
    async with SessionLocal() as session:
        f = await session.get(BankFile, file_id)
        if f is None or f.status in {"completed", "completed_with_warnings", "failed", "quarantined"}:
            return

        # Clear results of any earlier attempt (retry) and open a new job
        for model in (Transaction, ValidationError, Anomaly, CorrectionSuggestion):
            col = Transaction.source_file_id if model is Transaction else model.file_id
            await session.execute(delete(model).where(col == file_id))
        attempt = f.retry_count + 1
        job = ProcessingJob(file_id=f.id, attempt_number=attempt, status="processing", started_at=utcnow(),
                            current_stage="queued", progress_percentage=0.0)
        session.add(job)
        f.started_at, f.completed_at, f.error_summary, f.can_retry = utcnow(), None, None, False
        f.valid_record_count = f.rejected_record_count = f.anomaly_count = 0
        f.total_records = None
        f.status = "processing"
        await _log(session, f.id, "queued", f"Attempt {attempt} started")
        await session.commit()
        await hub.broadcast("file.processing_started", {
            "file_id": f.id, "batch_id": f.batch_id, "status": "processing",
            "progress_percentage": 0.0, "current_stage": "queued",
        })
        await _refresh_batch_status(session, f.batch_id)
        await session.commit()

        t0 = time.monotonic()
        try:
            # ---- parsing
            await _advance(session, f, job, "parsing", "processing")
            try:
                df = await asyncio.to_thread(parse_file, f.stored_path, f.file_type)
            except ParseError as exc:
                raise _Fail(str(exc), status="failed", code="PARSE_ERROR", retryable=False) from exc

            # ---- schema validation (file level)
            await _advance(session, f, job, "schema_validation", "validating")
            mapping, missing = map_columns(list(df.columns))
            if missing:
                raise _Fail(
                    "Missing required column(s): " + ", ".join(missing) + ". The file was quarantined; upload a corrected file.",
                    status="quarantined", code="SCHEMA_MISMATCH", retryable=False,
                )
            if len(df) == 0:
                raise _Fail("The file has a header but no records.", status="quarantined", code="NO_RECORDS", retryable=False)
            f.total_records = len(df)

            # ---- record validation + anomaly detection (CPU work off the event loop)
            await _advance(session, f, job, "record_validation", "validating")
            rows = [
                {canon: ("" if rec[col] is None else str(rec[col])) for canon, col in mapping.items()}
                for rec in df.to_dict("records")
            ]
            results: list[RowResult] = await asyncio.to_thread(_validate_all, rows)
            f.valid_record_count = sum(1 for r in results if r.valid)
            f.rejected_record_count = len(results) - f.valid_record_count
            await session.commit()
            await hub.broadcast("file.validation_completed", {
                "file_id": f.id, "valid_record_count": f.valid_record_count,
                "rejected_record_count": f.rejected_record_count,
            })

            await _advance(session, f, job, "anomaly_detection", "validating")
            contamination = float(await get_setting(session, "anomaly_contamination"))
            tx_rows = [
                ml.TxRow(r.row_number, r.transaction_id, r.account_number, r.amount, r.timestamp, r.transaction_type)
                for r in results if r.valid
            ]
            anomalies, method = await asyncio.to_thread(ml.detect_anomalies, tx_rows, contamination)
            await _log(session, f.id, "anomaly_detection", f"Anomaly method: {method}; {len(anomalies)} flagged")

            # ---- loading
            await _advance(session, f, job, "loading", "loading")
            saved_anomalies = await _load_results(session, f, rows, results, anomalies)
            f.anomaly_count = len(saved_anomalies)
            await session.commit()
            for a in saved_anomalies[:25]:  # cap events so a noisy file can't flood sockets
                await hub.broadcast("file.anomaly_detected", {
                    "file_id": f.id, "anomaly_id": a.id, "anomaly_type": a.anomaly_type, "severity": a.severity,
                })

            # ---- finalize
            await _advance(session, f, job, "finalizing")
            now = utcnow()
            if f.valid_record_count == 0:
                f.status = "quarantined"
                f.error_summary = "Every record failed validation."
                f.can_retry = False
            elif f.rejected_record_count or f.anomaly_count:
                f.status = "completed_with_warnings"
                f.error_summary = f"{f.rejected_record_count} rejected record(s), {f.anomaly_count} anomaly(ies) flagged."
            else:
                f.status = "completed"
            f.progress_percentage, f.current_stage, f.completed_at = 100.0, "finalizing", now
            f.actual_duration_seconds = round(time.monotonic() - t0, 3)
            job.status, job.progress_percentage, job.completed_at = f.status, 100.0, now
            await _log(session, f.id, "finalizing", f"Finished with status {f.status}")
            await _refresh_batch_status(session, f.batch_id)
            record_audit(session, None, "file.processed", "file", f.id,
                         {"status": f.status, "valid": f.valid_record_count, "rejected": f.rejected_record_count})
            await session.commit()
            if f.status == "quarantined":
                await hub.broadcast("file.failed", {"file_id": f.id, "batch_id": f.batch_id, "error_message": f.error_summary})
            else:
                await hub.broadcast("file.completed", {"file_id": f.id, "batch_id": f.batch_id, "status": f.status})
        except _Fail as exc:
            await _fail(session, f, job, exc)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("Processing failed for %s", file_id)
            await _fail(session, f, job, _Fail(f"Unexpected processing error ({type(exc).__name__}).", code="UNEXPECTED_ERROR"))


def _validate_all(rows: list[dict[str, str]]) -> list[RowResult]:
    seen: set[str] = set()
    out: list[RowResult] = []
    now = datetime.now(timezone.utc)
    for i, raw in enumerate(rows, start=1):
        res = validate_row(raw, i, seen, now=now)
        tid = res.transaction_id
        if tid:
            seen.add(tid)
        out.append(res)
    return out


async def _load_results(
    session: AsyncSession, f: BankFile, rows: list[dict[str, str]], results: list[RowResult],
    anomalies: list[ml.AnomalyResult],
) -> list[Anomaly]:
    from app.services.validation import mask_account

    for start in range(0, len(results), INSERT_CHUNK):
        for raw, res in zip(rows[start:start + INSERT_CHUNK], results[start:start + INSERT_CHUNK]):
            session.add(Transaction(
                source_file_id=f.id, row_number=res.row_number, transaction_id=res.transaction_id[:100],
                account_reference=mask_account(raw.get("account_number")),
                amount=format(res.amount, "f") if res.amount is not None else (raw.get("amount") or "")[:40],
                currency=(res.currency or raw.get("currency") or "")[:20],
                transaction_timestamp=res.timestamp.isoformat() if res.timestamp else (raw.get("transaction_timestamp") or "")[:40],
                transaction_type=(res.transaction_type or raw.get("transaction_type") or "")[:40],
                validation_status="valid" if res.valid else "rejected",
                raw_data=raw,
            ))
            for issue in res.issues:
                err = ValidationError(
                    file_id=f.id, scope="record", row_number=res.row_number, field_name=issue.field,
                    original_value=issue.original, error_code=issue.code, error_message=issue.message,
                    severity=issue.severity, resolution_status="suggested" if issue.suggestion else "open",
                    suggested_value=issue.suggestion.value if issue.suggestion else None,
                    confidence_score=issue.suggestion.confidence if issue.suggestion else None,
                )
                session.add(err)
                if issue.suggestion:
                    await session.flush()
                    session.add(CorrectionSuggestion(
                        validation_error_id=err.id, file_id=f.id, field_name=issue.field,
                        original_value=issue.original, suggested_value=issue.suggestion.value,
                        confidence_score=issue.suggestion.confidence, method=issue.suggestion.method,
                        explanation=issue.suggestion.explanation,
                    ))
        await session.flush()
    saved: list[Anomaly] = []
    for a in anomalies:
        row = Anomaly(
            file_id=f.id, transaction_reference=a.transaction_id, row_number=a.row_number,
            anomaly_type=a.anomaly_type, severity=a.severity, anomaly_score=round(a.score, 4),
            explanation=a.explanation, recommended_action=a.recommended_action,
        )
        session.add(row)
        saved.append(row)
    await session.flush()
    return saved
