import hashlib
import os
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile
from sqlalchemy import select

from app.core.config import settings
from app.deps import CurrentUser, Pagination, Session, paginate, require
from app.models import Batch, BankFile, ProcessingPrediction, User, uuid_str
from app.schemas import BatchOut, Paginated
from app.services import ml
from app.services.audit import record_audit
from app.services.parsing import detect_file_type, sniff_matches_extension
from app.services.processing import manager
from app.services.realtime import hub

router = APIRouter(prefix="/batches", tags=["batches"])

_CHUNK = 1024 * 1024


async def _save_upload(upload: UploadFile, dest: Path) -> tuple[int, str, bytes]:
    """Streams to disk enforcing the size limit; returns (size, sha256, first bytes)."""
    size, digest, head = 0, hashlib.sha256(), b""
    with open(dest, "wb") as out:
        while chunk := await upload.read(_CHUNK):
            size += len(chunk)
            if size > settings.max_file_size_bytes:
                raise HTTPException(413, f"'{upload.filename}' is larger than the {settings.max_file_size_mb} MB limit.")
            if not head:
                head = chunk[:16]
            digest.update(chunk)
            out.write(chunk)
    return size, digest.hexdigest(), head


@router.post("", response_model=BatchOut, status_code=201)
async def create_batch(
    session: Session,
    user: Annotated[User, require("files:upload")],
    files: Annotated[list[UploadFile], File(description="1 to 5 CSV, JSON or Excel files")],
) -> Batch:
    if not files:
        raise HTTPException(400, "Select at least one file.")
    if len(files) > settings.max_files_per_batch:
        raise HTTPException(400, f"A batch can hold at most {settings.max_files_per_batch} files.")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    batch = Batch(submitted_by_id=user.id, submitted_by_name=user.name, status="registered")
    seen_hashes: set[str] = set()
    predictions: list[ProcessingPrediction] = []

    try:
        history = (await session.execute(
            select(BankFile.file_size, BankFile.file_type, BankFile.actual_duration_seconds)
            .where(BankFile.status.in_(["completed", "completed_with_warnings"]),
                   BankFile.actual_duration_seconds.is_not(None))
            .order_by(BankFile.completed_at.desc()).limit(500)
        )).all()
        history_rows = [(int(s), t, float(d)) for s, t, d in history]

        for upload in files:
            name = os.path.basename(upload.filename or "").strip()
            file_type = detect_file_type(name)
            if not name or file_type is None:
                raise HTTPException(400, f"'{name or 'unnamed file'}' is not supported. Use .csv, .json, .xlsx or .xls.")
            file_id = uuid_str()
            dest = upload_dir / f"{file_id}{Path(name).suffix.lower()}"  # never trust the client filename on disk
            written.append(dest)
            size, sha, head = await _save_upload(upload, dest)
            if size == 0:
                raise HTTPException(400, f"'{name}' is empty.")
            if not sniff_matches_extension(head, file_type):
                raise HTTPException(400, f"'{name}' does not look like a valid {file_type.upper()} file.")
            if sha in seen_hashes:
                raise HTTPException(400, f"'{name}' is an exact duplicate of another file in this batch.")
            seen_hashes.add(sha)

            est = ml.predict_duration(size, file_type, history_rows)
            bank_file = BankFile(
                id=file_id, original_filename=name[:255], stored_path=str(dest), file_type=file_type,
                file_size=size, file_hash=sha, status="queued", current_stage="queued",
                predicted_duration_seconds=round(est.seconds, 3),
            )
            batch.files.append(bank_file)
            predictions.append(ProcessingPrediction(
                file_id=file_id, predicted_duration_seconds=round(est.seconds, 3),
                lower_bound_seconds=round(est.lower, 3), upper_bound_seconds=round(est.upper, 3),
                model_version=est.version, is_fallback=est.is_fallback,
            ))

        session.add(batch)
        await session.flush()  # files must exist before predictions (no ORM relationship orders them)
        session.add_all(predictions)
        record_audit(session, user, "batch.submitted", "batch", batch.id,
                     {"files": [f.original_filename for f in batch.files]})
        await session.commit()
    except BaseException:
        await session.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        raise

    file_ids = [f.id for f in batch.files]
    await hub.broadcast("batch.registered", {"batch_id": batch.id, "file_ids": file_ids})
    for f in batch.files:
        await hub.broadcast("file.queued", {"file_id": f.id, "batch_id": batch.id})
        await manager.enqueue(f.id)
    return batch


@router.get("", response_model=Paginated[BatchOut])
async def list_batches(session: Session, _: CurrentUser, page: Pagination) -> Paginated[BatchOut]:
    items, total = await paginate(session, select(Batch).order_by(Batch.submitted_at.desc()), page)
    return Paginated[BatchOut](items=[BatchOut.model_validate(b) for b in items], total=total,
                               page=page.page, page_size=page.page_size)


@router.get("/{batch_id}", response_model=BatchOut)
async def get_batch(batch_id: str, session: Session, _: CurrentUser) -> Batch:
    batch = await session.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(404, "Batch not found.")
    return batch
