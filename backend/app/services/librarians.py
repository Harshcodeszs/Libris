"""Atomic Staff Account and regular Librarian profile lifecycle operations."""

from sqlalchemy import String, cast, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.core.security import hash_password
from app.models.account import Account
from app.models.auth_token import AuthToken
from app.models.librarian import Librarian
from app.schemas.librarian import LibrarianCreateIn, LibrarianUpdateIn
from app.services.sessions import revoke_sessions


def _email_conflict(db: Session, error: IntegrityError) -> None:
    db.rollback()
    if (getattr(error.orig, "sqlstate", None) == "23505"
            and getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            == "account_email_key"):
        raise HTTPException(409, "Account email already exists") from None
    raise error


def _invalidate_resets(db: Session, account_id: int) -> None:
    db.execute(delete(AuthToken).where(
        AuthToken.account_id == account_id,
        AuthToken.token_type == "password_reset",
        AuthToken.used_at.is_(None),
    ))


def _target(db: Session, librarian_id: int) -> tuple[Librarian, Account]:
    if librarian_id == 1209021:
        raise HTTPException(403, "Reserved Superlibrarian account is protected")
    account_id = db.scalar(select(Librarian.account_id).where(
        Librarian.librarian_id == librarian_id, Librarian.role == "Librarian",
        Librarian.deleted_at.is_(None),
    ))
    if account_id is None:
        raise HTTPException(404, "Librarian not found")
    account = db.scalar(select(Account).where(
        Account.account_id == account_id,
    ).with_for_update())
    profile = db.scalar(select(Librarian).where(
        Librarian.librarian_id == librarian_id,
    ).with_for_update())
    if (account is None or account.account_type != "Staff" or not account.is_active
            or profile is None or profile.role != "Librarian"
            or profile.deleted_at is not None or profile.account_id != account.account_id):
        raise HTTPException(404, "Librarian not found")
    return profile, account


def create_librarian(db: Session, data: LibrarianCreateIn) -> int:
    try:
        if db.scalar(select(Account.account_id).where(Account.email == data.email)) is not None:
            raise HTTPException(409, "Account email already exists")
        account = Account(
            email=data.email, password_hash=hash_password(data.temporary_password),
            account_type="Staff", is_active=True, must_change_password=True,
            mfa_enabled=False, mfa_secret=None,
        )
        db.add(account)
        db.flush()
        librarian_id = db.scalar(select(func.public.create_librarian(
            account.account_id, data.first_name, data.last_name, cast("Librarian", String(20)),
        )))
        db.commit()
        return librarian_id
    except IntegrityError as error:
        _email_conflict(db, error)
    except Exception:
        db.rollback()
        raise


def update_librarian(db: Session, librarian_id: int, data: LibrarianUpdateIn) -> None:
    try:
        profile, account = _target(db, librarian_id)
        if data.email != account.email:
            if db.scalar(select(Account.account_id).where(Account.email == data.email)) is not None:
                raise HTTPException(409, "Account email already exists")
            account.email = data.email
            revoke_sessions(db, account.account_id)
            _invalidate_resets(db, account.account_id)
        if data.temporary_password is not None:
            account.password_hash = hash_password(data.temporary_password)
            account.must_change_password = True
            revoke_sessions(db, account.account_id)
            _invalidate_resets(db, account.account_id)
        db.execute(select(func.public.update_librarian_profile(
            profile.librarian_id, data.first_name, data.last_name,
        )))
        db.commit()
    except IntegrityError as error:
        _email_conflict(db, error)
    except Exception:
        db.rollback()
        raise


def deactivate_librarian(db: Session, librarian_id: int) -> None:
    try:
        profile, account = _target(db, librarian_id)
        account.is_active = False
        revoke_sessions(db, account.account_id)
        _invalidate_resets(db, account.account_id)
        db.execute(select(func.public.soft_delete_librarian(profile.librarian_id)))
        db.commit()
    except Exception:
        db.rollback()
        raise
