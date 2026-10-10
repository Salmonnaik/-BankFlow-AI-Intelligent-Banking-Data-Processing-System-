import logging

from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import User

log = logging.getLogger("bankflow.seed")

DEMO_USERS = [
    ("Demo Administrator", "admin@bankflow.demo", "administrator"),
    ("Demo Operator", "operator@bankflow.demo", "operator"),
    ("Demo Viewer", "viewer@bankflow.demo", "viewer"),
]


async def seed_demo_users() -> None:
    if not settings.seed_demo_users:
        return
    async with SessionLocal() as session:
        if (await session.execute(select(func.count()).select_from(User))).scalar_one():
            return
        pw = hash_password(settings.demo_password)
        for name, email, role in DEMO_USERS:
            session.add(User(name=name, email=email, role=role, password_hash=pw))
        await session.commit()
        log.warning("Seeded demo users (password from BANKFLOW_DEMO_PASSWORD). Disable in production.")
