from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AuthSettings, get_auth_settings
from app.db.session import get_db, get_engine
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.models.librarian import Librarian
from app.models.student import Student
from app.services.sessions import touch_full_session


@dataclass(frozen=True)
class Principal:
    account: Account
    profile: Student | Librarian
    role: str
    scope: str
    session: AuthSession


def authorize(
    scope: str,
    account_type: str,
    role: str,
    roles: set[str],
    *,
    email_verified: bool = True,
    active: bool = True,
    mfa_verified: bool = True,
) -> None:
    if not active:
        raise HTTPException(status_code=403, detail="Inactive account")
    if scope != "full":
        raise HTTPException(status_code=403, detail="Authentication incomplete")
    if (account_type == "Student" and (role != "Student" or not email_verified)) or (
        account_type == "Staff" and (role not in {"Librarian", "Superlibrarian"} or not mfa_verified)
    ):
        raise HTTPException(status_code=403, detail="Account is not eligible")
    if role not in roles:
        raise HTTPException(status_code=403, detail="Insufficient role")


def current_principal(
    request: Request,
    db: Session = Depends(get_db),
    settings: AuthSettings = Depends(get_auth_settings),
) -> Principal:
    token = request.cookies.get("lblms_session")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            options={"require": ["sub", "jti", "exp", "iat", "scope"]},
        )
        account_id = int(payload["sub"])
        session_id = UUID(payload["jti"])
        if payload["scope"] not in {"full", "password_change", "mfa_enroll", "mfa_pending"}:
            raise ValueError("Unknown scope")
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid session") from None
    session = db.get(AuthSession, session_id)
    if session is None or session.account_id != account_id or session.revoked_at is not None or (
        session.expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(status_code=401, detail="Session expired")
    account = db.get(Account, account_id)
    if account is None or not account.is_active:
        raise HTTPException(status_code=401, detail="Account unavailable")
    if account.account_type == "Student":
        profile = db.scalar(select(Student).where(Student.account_id == account_id))
        role = "Student"
        if account.email_verified_at is None:
            raise HTTPException(status_code=403, detail="Email not verified")
    elif account.account_type == "Staff":
        profile = db.scalar(select(Librarian).where(Librarian.account_id == account_id))
        role = profile.role if profile is not None else ""
        if profile is not None and profile.deleted_at is not None:
            raise HTTPException(status_code=403, detail="Staff profile deactivated")
    else:
        raise HTTPException(status_code=403, detail="Invalid account type")
    if profile is None:
        raise HTTPException(status_code=403, detail="Profile missing")
    if payload["scope"] == "full" and not touch_full_session(
        get_engine(), session_id, account_id, account.account_type
    ):
        raise HTTPException(status_code=401, detail="Session expired")
    return Principal(account, profile, role, payload["scope"], session)


def full_principal(principal: Principal = Depends(current_principal)) -> Principal:
    authorize(
        principal.scope, principal.account.account_type, principal.role,
        {"Student", "Librarian", "Superlibrarian"},
        email_verified=principal.account.email_verified_at is not None,
        mfa_verified=not principal.account.must_change_password
        and (principal.account.account_type != "Staff" or principal.account.mfa_enabled),
    )
    return principal


def require_roles(*roles: str):
    def dependency(principal: Principal = Depends(full_principal)) -> Principal:
        authorize(principal.scope, principal.account.account_type, principal.role, set(roles))
        return principal
    return dependency


def verify_origin(request: Request, settings: AuthSettings = Depends(get_auth_settings)) -> None:
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if request.headers.get("origin") != settings.allowed_origin:
            raise HTTPException(status_code=403, detail="Origin not allowed")
