import re
import time
from datetime import datetime, timedelta, timezone
from threading import Lock

from fastapi import HTTPException
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.core.security import (
    hash_password, issue_one_time_token, token_digest, valid_password, verify_password,
)
from app.models.account import Account
from app.models.auth_token import AuthToken
from app.models.librarian import Librarian
from app.models.student import Student
from app.schemas.auth import RegisterIn
from app.services.email import EmailSender
from app.services.sessions import revoke_sessions


class AuthThrottle:
    """Best-effort per-process throttle for local development."""

    def __init__(self, limit: int = 5, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._attempts: dict[str, list[float]] = {}
        self._lock = Lock()

    def check(self, key: str, *, now: float | None = None) -> None:
        current = time.monotonic() if now is None else now
        with self._lock:
            if len(self._attempts) > 10_000:
                self._attempts = {
                    item: timestamps for item, values in self._attempts.items()
                    if (timestamps := [t for t in values if current - t < self.window_seconds])
                }
            attempts = [
                t for t in self._attempts.get(key, []) if current - t < self.window_seconds
            ]
            if len(attempts) >= self.limit:
                raise HTTPException(429, "Too many authentication requests")
            attempts.append(current)
            self._attempts[key] = attempts


auth_throttle = AuthThrottle()


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _token(db: Session, account_id: int, purpose: str, minutes: int) -> str:
    raw = issue_one_time_token()
    now = datetime.now(timezone.utc)
    db.add(
        AuthToken(
            account_id=account_id, token_hash=token_digest(raw), token_type=purpose,
            created_at=now, expires_at=now + timedelta(minutes=minutes),
        )
    )
    return raw


def register_student(db: Session, data: RegisterIn, sender: EmailSender) -> None:
    email = normalize_email(data.email)
    phone = re.sub(r"\D", "", data.contact_number)
    if not email.endswith("@gmail.com") or not re.fullmatch(r"[^@\s]+@gmail\.com", email):
        raise HTTPException(422, "Student registration requires a Gmail address")
    if not valid_password(data.password) or not data.first_name.strip() or not data.last_name.strip():
        raise HTTPException(422, "Invalid profile or password")
    if phone.startswith("639") and len(phone) == 12:
        phone = "0" + phone[2:]
    if not re.fullmatch(r"09\d{9}", phone):
        raise HTTPException(422, "Invalid contact number")
    with db.begin():
        if db.scalar(select(Account.account_id).where(Account.email == email)) is not None:
            raise HTTPException(409, "Account already registered")
        account = Account(
            email=email, password_hash=hash_password(data.password), account_type="Student",
            email_verified_at=None, is_active=False, must_change_password=False, mfa_enabled=False,
        )
        db.add(account)
        db.flush()
        db.execute(
            text(
                "SELECT public.create_student(:account_id, :first_name, :last_name, :contact)"
            ),
            {
                "account_id": account.account_id, "first_name": data.first_name.strip(),
                "last_name": data.last_name.strip(), "contact": phone,
            },
        ).scalar_one()
        raw = _token(db, account.account_id, "email_verification", 24 * 60)
    sender.send_link(email, "email_verification", raw)


def resend_verification(db: Session, email: str, sender: EmailSender) -> None:
    normalized = normalize_email(email)
    raw = None
    with db.begin():
        account = db.scalar(
            select(Account).where(Account.email == normalized).with_for_update()
        )
        if account is not None and account.account_type == "Student" and account.email_verified_at is None:
            db.execute(
                delete(AuthToken).where(
                    AuthToken.account_id == account.account_id,
                    AuthToken.token_type == "email_verification",
                    AuthToken.used_at.is_(None),
                )
            )
            raw = _token(db, account.account_id, "email_verification", 24 * 60)
    if raw is not None:
        sender.send_link(normalized, "email_verification", raw)


def _consume(db: Session, raw: str, purpose: str) -> Account:
    digest = token_digest(raw)
    record = db.scalar(select(AuthToken).where(AuthToken.token_hash == digest))
    if record is None or record.token_type != purpose:
        raise HTTPException(400, "Invalid or expired token")
    account = db.scalar(
        select(Account).where(Account.account_id == record.account_id).with_for_update()
    )
    record = db.scalar(select(AuthToken).where(AuthToken.token_id == record.token_id).with_for_update())
    if account is None or record is None or record.used_at is not None or (
        record.expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(400, "Invalid or expired token")
    record.used_at = datetime.now(timezone.utc)
    return account


def verify_email(db: Session, raw: str) -> None:
    with db.begin():
        account = _consume(db, raw, "email_verification")
        if account.account_type != "Student" or account.email_verified_at is not None:
            raise HTTPException(400, "Invalid or expired token")
        account.email_verified_at = datetime.now(timezone.utc)
        account.is_active = True


def request_password_reset(db: Session, email: str, sender: EmailSender) -> None:
    normalized = normalize_email(email)
    raw = None
    with db.begin():
        account = db.scalar(
            select(Account).where(Account.email == normalized).with_for_update()
        )
        if account is not None and account.is_active:
            db.execute(
                delete(AuthToken).where(
                    AuthToken.account_id == account.account_id,
                    AuthToken.token_type == "password_reset",
                    AuthToken.used_at.is_(None),
                )
            )
            raw = _token(db, account.account_id, "password_reset", 15)
    if raw is not None:
        sender.send_link(normalized, "password_reset", raw)


def reset_password(db: Session, raw: str, password: str) -> None:
    if not valid_password(password):
        raise HTTPException(422, "Password needs 8 characters, a letter, and a number")
    with db.begin():
        account = _consume(db, raw, "password_reset")
        if not account.is_active:
            raise HTTPException(400, "Invalid or expired token")
        account.password_hash = hash_password(password)
        if account.account_type == "Staff":
            account.must_change_password = True
        revoke_sessions(db, account.account_id)


def login_credentials(db: Session, email: str, password: str) -> Account:
    account = db.scalar(select(Account).where(Account.email == normalize_email(email)))
    if account is None or not verify_password(password, account.password_hash) or not account.is_active:
        raise HTTPException(401, "Invalid email or password")
    if account.account_type == "Student":
        profile = db.scalar(select(Student).where(Student.account_id == account.account_id))
        if account.email_verified_at is None or profile is None:
            raise HTTPException(401, "Invalid email or password")
    elif account.account_type == "Staff":
        profile = db.scalar(select(Librarian).where(Librarian.account_id == account.account_id))
        if profile is None or profile.deleted_at is not None:
            raise HTTPException(401, "Invalid email or password")
    else:
        raise HTTPException(401, "Invalid email or password")
    return account
