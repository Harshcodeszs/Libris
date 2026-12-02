"""Authenticated Librarian profile and Superlibrarian directory reads."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_roles, verify_origin
from app.core.security import valid_password
from app.db.session import get_db
from app.models.account import Account
from app.models.borrow import Borrow
from app.schemas.librarian import (
    LibrarianCreateIn, LibrarianPage, LibrarianRead, LibrarianUpdateIn, StaffLibrarianRead,
)
from app.services.librarians import (
    create_librarian as create_staff, deactivate_librarian as deactivate_staff,
    update_librarian as update_staff,
)
from app.services.sessions import require_csrf


router = APIRouter(prefix="/librarians", tags=["librarians"])
staff_reader = require_roles("Librarian", "Superlibrarian")
super_reader = require_roles("Superlibrarian")
LIBRARIAN_COLUMNS = (
    "librarian_id", "account_id", "first_name", "last_name",
    "role", "created_at", "deleted_at",
)


def _literal_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _librarian_query(librarians):
    processed_loans = (
        select(func.count())
        .where(
            Borrow.processed_by_id == librarians.c.librarian_id,
            Borrow.status.in_(("active", "returned")),
        )
        .correlate(librarians)
        .scalar_subquery()
    )
    return select(
        librarians.c.librarian_id, librarians.c.first_name, librarians.c.last_name,
        librarians.c.role, librarians.c.created_at, Account.email,
        Account.must_change_password, Account.is_active,
        processed_loans.label("processed_loan_count"),
    ).select_from(librarians.join(
        Account, librarians.c.account_id == Account.account_id
    )).where(Account.account_type == "Staff", librarians.c.deleted_at.is_(None))


@router.get("/me", response_model=LibrarianRead)
def get_my_librarian_profile(
    principal: Principal = Depends(staff_reader),
    db: Session = Depends(get_db),
) -> LibrarianRead:
    librarians = func.public.get_librarian(
        principal.profile.librarian_id
    ).table_valued(*LIBRARIAN_COLUMNS).alias("librarians")
    row = db.execute(_librarian_query(librarians)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Librarian not found")
    return LibrarianRead.model_validate(row)


@router.get("", response_model=LibrarianPage)
def list_librarians(
    q: str | None = Query(default=None, max_length=100),
    role: Literal["Librarian", "Superlibrarian"] = "Librarian",
    is_active: bool = True,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(super_reader),
    db: Session = Depends(get_db),
) -> LibrarianPage:
    librarians = func.public.get_librarians().table_valued(
        *LIBRARIAN_COLUMNS
    ).alias("librarians")
    filtered = _librarian_query(librarians).where(
        librarians.c.role == role, Account.is_active == is_active
    )
    if q and q.strip():
        pattern = _literal_pattern(q.strip())
        filtered = filtered.where(or_(
            func.concat_ws(" ", librarians.c.first_name, librarians.c.last_name).ilike(
                pattern, escape="\\"
            ),
            Account.email.ilike(pattern, escape="\\"),
            cast(librarians.c.librarian_id, String).ilike(pattern, escape="\\"),
        ))
    total = db.scalar(select(func.count()).select_from(
        filtered.with_only_columns(librarians.c.librarian_id).order_by(None).subquery()
    ))
    rows = db.execute(filtered.order_by(
        func.lower(librarians.c.first_name), func.lower(librarians.c.last_name),
        librarians.c.librarian_id,
    ).limit(limit).offset(offset)).mappings().all()
    return LibrarianPage(items=[StaffLibrarianRead.model_validate(row) for row in rows],
                         total=total, limit=limit, offset=offset)


@router.get("/{librarian_id}", response_model=StaffLibrarianRead)
def get_librarian(
    librarian_id: int,
    principal: Principal = Depends(super_reader),
    db: Session = Depends(get_db),
) -> StaffLibrarianRead:
    librarians = func.public.get_librarian(librarian_id).table_valued(
        *LIBRARIAN_COLUMNS
    ).alias("librarians")
    row = db.execute(_librarian_query(librarians)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Librarian not found")
    return StaffLibrarianRead.model_validate(row)


def _written_profile(db: Session, librarian_id: int) -> StaffLibrarianRead:
    librarians = func.public.get_librarian(librarian_id).table_valued(
        *LIBRARIAN_COLUMNS
    ).alias("librarians")
    row = db.execute(_librarian_query(librarians)).mappings().one()
    return StaffLibrarianRead.model_validate(row)


def _validate_temporary_password(password: str | None) -> None:
    if password is not None and (len(password) > 128 or not valid_password(password)):
        raise HTTPException(422, "Temporary password needs 8–128 characters, a letter, and a number")


@router.post("", response_model=StaffLibrarianRead, status_code=201)
def create_librarian(
    data: LibrarianCreateIn,
    principal: Principal = Depends(super_reader),
    _: None = Depends(require_csrf),
    origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffLibrarianRead:
    _validate_temporary_password(data.temporary_password)
    return _written_profile(db, create_staff(db, data))


@router.put("/{librarian_id}", response_model=StaffLibrarianRead)
def update_librarian(
    data: LibrarianUpdateIn,
    librarian_id: int = Path(ge=1),
    principal: Principal = Depends(super_reader),
    _: None = Depends(require_csrf),
    origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffLibrarianRead:
    _validate_temporary_password(data.temporary_password)
    update_staff(db, librarian_id, data)
    return _written_profile(db, librarian_id)


@router.delete("/{librarian_id}", status_code=204)
def deactivate_librarian(
    librarian_id: int = Path(ge=1),
    principal: Principal = Depends(super_reader),
    _: None = Depends(require_csrf),
    origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> Response:
    deactivate_staff(db, librarian_id)
    return Response(status_code=204)
