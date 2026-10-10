"""Server-side mirror of the frontend's src/utils/permissions.ts. The backend is the source of truth."""

PERMISSIONS: dict[str, tuple[str, ...]] = {
    "files:upload": ("administrator", "operator"),
    "files:retry": ("administrator", "operator"),
    "files:export": ("administrator", "operator", "viewer"),
    "corrections:review": ("administrator", "operator"),
    "audit:view": ("administrator", "operator"),
    "settings:manage": ("administrator",),
}


def role_can(role: str | None, permission: str) -> bool:
    return bool(role) and role in PERMISSIONS.get(permission, ())
