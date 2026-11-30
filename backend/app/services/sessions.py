import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, Response
from sqlalchemy import func, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import AuthSettings
from app.core.security import issue_jwt
from app.models.auth_session import AuthSession

FULL_LIFETIME = timedelta(hours=8)
SCOPE_LIFETIMES = {
    "password_change": timedelta(minutes=10),
    "mfa_enroll": timedelta(minutes=10),
    "mfa_pending": timedelta(minutes=5),
    "full": FULL_LIFETIME,
}
IDLE_LIMITS = {"Student": timedelta(minutes=60), "Staff": timedelta(minutes=30)}


def issue_session(db: Session, account_id: int, scope: str, settings: AuthSettings) -> tuple[str, int]:
    lifetime = SCOPE_LIFETIMES[scope]
    session_id = uuid4()
    now = datetime.now(timezone.utc)
    db.add(AuthSession(
        session_id=session_id, account_id=account_id, created_at=now,
        last_activity_at=now, expires_at=now + lifetime,
    ))
    db.flush()
    return issue_jwt(account_id, scope, settings.jwt_secret, lifetime, str(session_id)), int(
        lifetime.total_seconds()
    )


def touch_full_session(
    engine: Engine, session_id: UUID, account_id: int, account_type: str,
    *, now: datetime | None = None,
) -> bool:
    """Atomically enforce idle and absolute deadlines without committing endpoint work."""
    current = now if now is not None else func.statement_timestamp()
    cutoff = current - IDLE_LIMITS[account_type]
    statement = (
        update(AuthSession)
        .where(
            AuthSession.session_id == session_id,
            AuthSession.account_id == account_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > current,
            AuthSession.last_activity_at > cutoff,
        )
        .values(last_activity_at=current)
        .returning(AuthSession.session_id)
    )
    with engine.begin() as connection:
        return connection.execute(statement).scalar_one_or_none() is not None


def set_session_cookies(response: Response, token: str, age: int, settings: AuthSettings) -> None:
    csrf = secrets.token_urlsafe(32)
    response.set_cookie(
        "lblms_session", token, max_age=age, httponly=True, secure=settings.cookie_secure,
        samesite="lax", path="/",
    )
    response.set_cookie(
        "lblms_csrf", csrf, max_age=age, httponly=False, secure=settings.cookie_secure,
        samesite="lax", path="/",
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie("lblms_session", path="/")
    response.delete_cookie("lblms_csrf", path="/")


def require_csrf(request: Request) -> None:
    cookie = request.cookies.get("lblms_csrf")
    header = request.headers.get("x-csrf-token")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="CSRF check failed")


def revoke_sessions(db: Session, account_id: int) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.account_id == account_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
