"""Role-scoped borrowing history backed by the existing PostgreSQL read routines."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import Date, String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_roles, verify_origin
from app.db.session import get_db
from app.models.account import Account
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.librarian import Librarian
from app.models.student import Student
from app.schemas.borrow import (
    BorrowPage, BorrowRequestIn, DeskBorrowIn, EmptyBorrowIn, RejectBorrowIn,
    StaffBorrowPage, StaffBorrowRead, StaffOverdueSummary, StudentBorrowRead,
)
from app.services import borrows as borrowing
from app.services.sessions import require_csrf


router = APIRouter(prefix="/borrows", tags=["borrows"])
student_reader = require_roles("Student")
staff_reader = require_roles("Librarian", "Superlibrarian")
all_reader = require_roles("Student", "Librarian", "Superlibrarian")
BorrowStatus = Literal["pending", "active", "returned", "cancelled", "rejected"]
BORROW_COLUMNS = (
    "borrow_id", "student_id", "book_id", "processed_by_id", "status",
    "request_date", "borrow_date", "approved_date", "due_date", "return_date",
    "rejected_date", "rejection_reason", "cancelled_date",
)


def _literal_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _borrow_query(borrows):
    """Join base routine rows to real related rows, including soft-deleted history."""
    return select(
        *(borrows.c[name] for name in BORROW_COLUMNS),
        Book.title.label("book_title"), Book.author.label("book_author"),
        Book.category.label("book_category"), Book.status.label("book_status"),
        Book.deleted_at.is_not(None).label("book_is_deleted"),
        Student.first_name.label("student_first_name"),
        Student.last_name.label("student_last_name"),
        Account.email.label("student_email"),
        Librarian.first_name.label("librarian_first_name"),
        Librarian.last_name.label("librarian_last_name"),
        Librarian.role.label("librarian_role"),
        Librarian.deleted_at.is_not(None).label("librarian_is_deleted"),
    ).select_from(
        borrows.join(Book, borrows.c.book_id == Book.book_id)
        .join(Student, borrows.c.student_id == Student.student_id)
        .join(Account, Student.account_id == Account.account_id)
        .outerjoin(Librarian, borrows.c.processed_by_id == Librarian.librarian_id)
    )


def _serialize(row, *, staff: bool):
    data = {field: row[field] for field in BORROW_COLUMNS}
    data["book"] = {
        "book_id": row["book_id"], "title": row["book_title"],
        "author": row["book_author"], "category": row["book_category"],
        "status": row["book_status"], "is_deleted": row["book_is_deleted"],
    }
    data["student"] = {
        "student_id": row["student_id"], "first_name": row["student_first_name"],
        "last_name": row["student_last_name"],
    }
    if staff:
        data["student"]["email"] = row["student_email"]
    data["librarian"] = (
        {
            "librarian_id": row["processed_by_id"],
            "first_name": row["librarian_first_name"],
            "last_name": row["librarian_last_name"],
            "role": row["librarian_role"],
            "is_deleted": row["librarian_is_deleted"],
        }
        if row["processed_by_id"] is not None else None
    )
    model = StaffBorrowRead if staff else StudentBorrowRead
    return model.model_validate(data)


def _filtered(query, borrows, q, status, *, staff, student_id=None, book_id=None):
    if student_id is not None:
        query = query.where(borrows.c.student_id == student_id)
    if book_id is not None:
        query = query.where(borrows.c.book_id == book_id)
    if status is not None:
        query = query.where(borrows.c.status == status)
    if q and q.strip():
        pattern = _literal_pattern(q.strip())
        matches = [
            Book.title.ilike(pattern, escape="\\"),
            Book.author.ilike(pattern, escape="\\"),
            cast(borrows.c.borrow_id, String).ilike(pattern, escape="\\"),
            cast(borrows.c.book_id, String).ilike(pattern, escape="\\"),
        ]
        if staff:
            matches.extend((
                func.concat_ws(" ", Student.first_name, Student.last_name).ilike(
                    pattern, escape="\\"
                ),
                Account.email.ilike(pattern, escape="\\"),
                cast(borrows.c.student_id, String).ilike(pattern, escape="\\"),
            ))
        query = query.where(or_(*matches))
    return query


def _page(db, filtered, borrows, limit, offset, *, staff):
    total = db.scalar(select(func.count()).select_from(
        filtered.with_only_columns(borrows.c.borrow_id).order_by(None).subquery()
    ))
    rows = db.execute(filtered.order_by(
        borrows.c.request_date.desc(), borrows.c.borrow_id.desc(),
    ).limit(limit).offset(offset)).mappings().all()
    items = [_serialize(row, staff=staff) for row in rows]
    model = StaffBorrowPage if staff else BorrowPage
    return model(items=items, total=total, limit=limit, offset=offset)


@router.get("/mine", response_model=BorrowPage)
def list_my_borrows(
    q: str | None = Query(default=None, max_length=100),
    status: BorrowStatus | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(student_reader),
    db: Session = Depends(get_db),
) -> BorrowPage:
    borrows = func.public.get_student_borrows(
        principal.profile.student_id
    ).table_valued(*BORROW_COLUMNS).alias("borrows")
    filtered = _filtered(_borrow_query(borrows), borrows, q, status, staff=False,
                         student_id=principal.profile.student_id)
    return _page(db, filtered, borrows, limit, offset, staff=False)


@router.get("", response_model=StaffBorrowPage)
def list_borrows(
    q: str | None = Query(default=None, max_length=100),
    status: BorrowStatus | None = None,
    student_id: int | None = Query(default=None, ge=1),
    book_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(staff_reader),
    db: Session = Depends(get_db),
) -> StaffBorrowPage:
    borrows = func.public.get_borrows().table_valued(*BORROW_COLUMNS).alias("borrows")
    filtered = _filtered(_borrow_query(borrows), borrows, q, status, staff=True,
                         student_id=student_id, book_id=book_id)
    return _page(db, filtered, borrows, limit, offset, staff=True)


@router.get("/overdue-summary", response_model=StaffOverdueSummary)
def staff_overdue_summary(
    principal: Principal = Depends(staff_reader),
    db: Session = Depends(get_db),
) -> StaffOverdueSummary:
    """Count all active overdue loans, including loans excluded from Fine estimates."""
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    due_local = cast(func.timezone("Asia/Manila", Borrow.due_date), Date)
    criteria = (
        Borrow.status == "active", Borrow.return_date.is_(None),
        Borrow.due_date.is_not(None), due_local < today,
    )
    total = db.scalar(select(func.count()).select_from(Borrow).where(*criteria))
    borrows = func.public.get_borrows().table_valued(*BORROW_COLUMNS).alias("borrows")
    preview_due_local = cast(func.timezone("Asia/Manila", borrows.c.due_date), Date)
    rows = db.execute(_borrow_query(borrows).where(
        borrows.c.status == "active", borrows.c.return_date.is_(None),
        borrows.c.due_date.is_not(None), preview_due_local < today,
    ).order_by(borrows.c.due_date.asc(), borrows.c.borrow_id.asc()).limit(5)).mappings().all()
    return StaffOverdueSummary(
        total=total, as_of_date=today,
        items=[_serialize(row, staff=True) for row in rows],
    )


@router.get("/{borrow_id}", response_model=StaffBorrowRead | StudentBorrowRead)
def get_borrow(
    borrow_id: int,
    principal: Principal = Depends(all_reader),
    db: Session = Depends(get_db),
) -> StaffBorrowRead | StudentBorrowRead:
    borrows = func.public.get_borrow(borrow_id).table_valued(
        *BORROW_COLUMNS
    ).alias("borrows")
    staff = principal.role != "Student"
    query = _borrow_query(borrows)
    if not staff:
        query = query.where(borrows.c.student_id == principal.profile.student_id)
    row = db.execute(query).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Borrow not found")
    return _serialize(row, staff=staff)


def _written(db: Session, borrow_id: int, *, staff: bool):
    rows = func.public.get_borrow(borrow_id).table_valued(*BORROW_COLUMNS).alias("borrows")
    row = db.execute(_borrow_query(rows)).mappings().one()
    return _serialize(row, staff=staff)


@router.post("/requests", response_model=StudentBorrowRead, status_code=201)
def request_borrow(
    data: BorrowRequestIn, principal: Principal = Depends(student_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StudentBorrowRead:
    return _written(db, borrowing.request(db, principal.profile.student_id, data.book_id),
                    staff=False)


@router.post("/{borrow_id}/cancel", response_model=StudentBorrowRead)
def cancel_borrow(
    data: EmptyBorrowIn | None = None, borrow_id: int = Path(ge=1),
    principal: Principal = Depends(student_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StudentBorrowRead:
    return _written(db, borrowing.cancel(db, borrow_id, principal.profile.student_id),
                    staff=False)


@router.post("/{borrow_id}/approve", response_model=StaffBorrowRead)
def approve_borrow(
    data: EmptyBorrowIn | None = None, borrow_id: int = Path(ge=1),
    principal: Principal = Depends(staff_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffBorrowRead:
    return _written(db, borrowing.approve(db, borrow_id, principal.profile.librarian_id),
                    staff=True)


@router.post("/{borrow_id}/reject", response_model=StaffBorrowRead)
def reject_borrow(
    data: RejectBorrowIn, borrow_id: int = Path(ge=1),
    principal: Principal = Depends(staff_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffBorrowRead:
    return _written(db, borrowing.reject(db, borrow_id, principal.profile.librarian_id,
                                         data.reason), staff=True)


@router.post("/desk", response_model=StaffBorrowRead, status_code=201)
def desk_borrow(
    data: DeskBorrowIn, principal: Principal = Depends(staff_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffBorrowRead:
    return _written(db, borrowing.desk(db, data.student_id, data.book_id,
                                       principal.profile.librarian_id), staff=True)


@router.post("/{borrow_id}/return", response_model=StaffBorrowRead)
def return_borrow(
    data: EmptyBorrowIn | None = None, borrow_id: int = Path(ge=1),
    principal: Principal = Depends(staff_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffBorrowRead:
    return _written(db, borrowing.return_loan(db, borrow_id), staff=True)
