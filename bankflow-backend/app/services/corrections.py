"""Applying a reviewed correction: re-validates the whole row so an approval can never make bad data 'valid'."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BankFile, CorrectionSuggestion, Transaction, User, ValidationError, utcnow
from app.services.audit import record_audit
from app.services.realtime import hub
from app.services.validation import mask_account, validate_row


async def approve_correction(
    session: AsyncSession, correction: CorrectionSuggestion, user: User, edited_value: str | None = None,
) -> CorrectionSuggestion:
    if correction.status != "pending":
        raise HTTPException(409, f"This correction was already {correction.status}.")
    error = await session.get(ValidationError, correction.validation_error_id)
    f = await session.get(BankFile, correction.file_id)
    if error is None or f is None or error.row_number is None:
        raise HTTPException(409, "The record this correction refers to no longer exists.")
    tx = (await session.execute(
        select(Transaction).where(Transaction.source_file_id == f.id, Transaction.row_number == error.row_number)
    )).scalar_one_or_none()
    if tx is None:
        raise HTTPException(409, "The record this correction refers to no longer exists.")

    new_value = (edited_value if edited_value is not None else correction.suggested_value).strip()
    field = correction.field_name
    raw = dict(tx.raw_data)
    raw[field] = new_value

    earlier_ids = set((await session.execute(
        select(Transaction.transaction_id).where(
            Transaction.source_file_id == f.id, Transaction.row_number < tx.row_number, Transaction.transaction_id != ""
        )
    )).scalars())
    result = validate_row(raw, tx.row_number, earlier_ids)
    still_bad = [i for i in result.issues if i.field == field]
    if still_bad:
        raise HTTPException(422, f"That value is still invalid: {still_bad[0].message}")

    # Apply
    tx.raw_data = raw
    tx.transaction_id = result.transaction_id[:100]
    tx.account_reference = mask_account(raw.get("account_number"))
    tx.amount = format(result.amount, "f") if result.amount is not None else (raw.get("amount") or "")[:40]
    tx.currency = (result.currency or raw.get("currency") or "")[:20]
    tx.transaction_timestamp = result.timestamp.isoformat() if result.timestamp else (raw.get("transaction_timestamp") or "")[:40]
    tx.transaction_type = (result.transaction_type or raw.get("transaction_type") or "")[:40]

    bad_fields = {i.field for i in result.issues}
    row_errors = (await session.execute(
        select(ValidationError).where(ValidationError.file_id == f.id, ValidationError.row_number == tx.row_number)
    )).scalars().all()
    for e in row_errors:
        if e.field_name not in bad_fields and e.resolution_status != "resolved":
            e.resolution_status = "resolved"

    now = utcnow()
    if edited_value is not None and edited_value != correction.suggested_value:
        correction.method = "manual"
        correction.explanation = f"Edited by {user.name} before approval (original suggestion: {correction.suggested_value})."
        correction.suggested_value = new_value
        error.suggested_value = new_value
    correction.status, correction.reviewed_by, correction.reviewed_at = "approved", user.name, now
    error.resolution_status = "resolved"

    if result.valid and tx.validation_status == "rejected":
        tx.validation_status = "valid"
        f.valid_record_count += 1
        f.rejected_record_count = max(f.rejected_record_count - 1, 0)
        if f.rejected_record_count == 0 and f.status == "completed_with_warnings" and f.anomaly_count == 0:
            f.status, f.error_summary = "completed", None
        elif f.status == "completed_with_warnings":
            f.error_summary = f"{f.rejected_record_count} rejected record(s), {f.anomaly_count} anomaly(ies) flagged."

    record_audit(session, user, "correction.approved", "correction", correction.id, {
        "file_id": f.id, "row_number": tx.row_number, "field": field,
        "original": "***" if field == "account_number" else correction.original_value,
        "applied": "***" if field == "account_number" else new_value,
        "method": correction.method, "row_now_valid": result.valid,
    })
    await session.commit()
    await hub.broadcast("correction.approved", {"correction_id": correction.id, "file_id": f.id})
    return correction


async def reject_correction(session: AsyncSession, correction: CorrectionSuggestion, user: User) -> CorrectionSuggestion:
    if correction.status != "pending":
        raise HTTPException(409, f"This correction was already {correction.status}.")
    correction.status, correction.reviewed_by, correction.reviewed_at = "rejected", user.name, utcnow()
    error = await session.get(ValidationError, correction.validation_error_id)
    if error is not None:
        error.resolution_status = "rejected"
    record_audit(session, user, "correction.rejected", "correction", correction.id, {"file_id": correction.file_id})
    await session.commit()
    return correction
