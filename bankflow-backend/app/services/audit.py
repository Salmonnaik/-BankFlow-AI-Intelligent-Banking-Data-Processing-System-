from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, SystemSetting, User

SETTING_DEFAULTS: dict[str, object] = {
    "max_retries": 3,
    "anomaly_contamination": 0.03,
}


def record_audit(
    session: AsyncSession,
    user: User | None,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    details: dict | None = None,
) -> None:
    """Adds an audit row to the caller's transaction so the audit entry commits atomically with the change."""
    session.add(AuditLog(
        user_id=user.id if user else None,
        user_email=user.email if user else "system",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
    ))


async def get_setting(session: AsyncSession, key: str):
    row = await session.get(SystemSetting, key)
    return row.value if row is not None else SETTING_DEFAULTS[key]
