from typing import Annotated

from fastapi import Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.permissions import role_can
from app.core.security import decode_token
from app.models import User

_bearer = HTTPBearer(auto_error=False)

Session = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    session: Session,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    unauthorized = HTTPException(status_code=401, detail="Your session has expired. Sign in again.",
                                 headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    claims = decode_token(creds.credentials)
    if not claims or "sub" not in claims:
        raise unauthorized
    user = await session.get(User, claims["sub"])
    if user is None or not user.is_active:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require(permission: str):
    async def _dep(user: CurrentUser) -> User:
        if not role_can(user.role, permission):
            raise HTTPException(status_code=403, detail="Your role does not allow this action.")
        return user

    return Depends(_dep)


class PageParams:
    def __init__(
        self,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=200)] = 25,
    ) -> None:
        self.page, self.page_size = page, page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


Pagination = Annotated[PageParams, Depends()]


async def paginate(session: AsyncSession, stmt: Select, params: PageParams) -> tuple[list, int]:
    total = (await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(stmt.limit(params.page_size).offset(params.offset))).scalars().all()
    return list(rows), total
