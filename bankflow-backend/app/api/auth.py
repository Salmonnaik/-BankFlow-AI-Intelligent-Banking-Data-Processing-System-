import time
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.core.security import create_access_token, hash_password, verify_password
from app.deps import CurrentUser, Session
from app.models import User
from app.schemas import LoginRequest, LoginResponse, UserOut
from app.services.audit import record_audit

router = APIRouter(prefix="/auth", tags=["auth"])

# Failed-login throttle (per client IP + email). In-memory: use Redis or a gateway limit when running several workers.
_FAIL_WINDOW_SECONDS, _FAIL_LIMIT = 300, 10
_failures: dict[str, deque[float]] = defaultdict(deque)


def _throttle_key(request: Request, email: str) -> str:
    return f"{request.client.host if request.client else 'unknown'}|{email}"


def _check_throttle(key: str) -> None:
    now = time.monotonic()
    q = _failures[key]
    while q and now - q[0] > _FAIL_WINDOW_SECONDS:
        q.popleft()
    if len(q) >= _FAIL_LIMIT:
        raise HTTPException(429, "Too many failed sign-in attempts. Wait a few minutes and try again.")


# Verified against when the email is unknown, so response time doesn't reveal which emails exist
_DUMMY_HASH = hash_password("not-a-real-password")


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, request: Request, session: Session) -> LoginResponse:
    email = body.email.strip().lower()
    key = _throttle_key(request, email)
    _check_throttle(key)
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    valid = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not valid or not user.is_active:
        _failures[key].append(time.monotonic())
        record_audit(session, None, "auth.login_failed", "user", None, {"email": body.email.strip().lower()[:254]})
        await session.commit()
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    _failures.pop(key, None)
    token, expires_in = create_access_token(user.id, user.role)
    record_audit(session, user, "auth.login", "user", user.id)
    await session.commit()
    return LoginResponse(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user
