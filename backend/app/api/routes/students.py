"""Authenticated Student profile and staff-directory reads."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, func, literal, or_, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_roles, verify_origin
from app.db.session import get_db
from app.models.account import Account
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.schemas.student import (
    StaffStudentPage, StaffStudentRead, StudentProfileUpdateIn, StudentRead,
)
from app.services.sessions import require_csrf
from app.services.students import update_own_student_profile


router = APIRouter(prefix="/students", tags=["students"])
student_reader = require_roles("Student")
staff_reader = require_roles("Librarian", "Superlibrarian")
STUDENT_COLUMNS = (
    "student_id", "account_id", "first_name", "last_name",
    "contact_number", "max_loan", "created_at",
)


def _literal_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _student_fields(students):
    active_count = (
        select(func.count())
        .where(Borrow.student_id == students.c.student_id, Borrow.status == "active")
        .correlate(students)
        .scalar_subquery()
    )
    total_borrows = (
        select(func.count())
        .where(Borrow.student_id == students.c.student_id,
               Borrow.status.in_(("active", "returned")))
        .correlate(students)
        .scalar_subquery()
    )
    unpaid_total = (
        select(func.coalesce(func.sum(Fine.amount), literal(Decimal("0.00"))))
        .where(Fine.student_id == students.c.student_id, Fine.status == "unpaid")
        .correlate(students)
        .scalar_subquery()
    )
    return (
        students.c.student_id, students.c.first_name, students.c.last_name,
        students.c.contact_number, students.c.max_loan, students.c.created_at,
        Account.email, Account.email_verified_at.is_not(None).label("email_verified"),
        Account.is_active, active_count.label("active_count"),
        total_borrows.label("total_borrows"), unpaid_total.label("unpaid_total"),
    )


def _student_query(students):
    return select(*_student_fields(students)).select_from(
        students.join(Account, students.c.account_id == Account.account_id)
    ).where(Account.account_type == "Student")


@router.get("/me", response_model=StudentRead)
def get_my_student_profile(
    principal: Principal = Depends(student_reader),
    db: Session = Depends(get_db),
) -> StudentRead:
    students = func.public.get_student(principal.profile.student_id).table_valued(
        *STUDENT_COLUMNS
    ).alias("students")
    row = db.execute(_student_query(students)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Student not found")
    return StudentRead.model_validate(row)


@router.put("/me", response_model=StudentRead)
def update_my_student_profile(
    data: StudentProfileUpdateIn,
    principal: Principal = Depends(student_reader),
    _: None = Depends(require_csrf),
    origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StudentRead:
    try:
        update_own_student_profile(
            db, principal.account.account_id, principal.profile.student_id, data,
        )
        students = func.public.get_student(
            principal.profile.student_id,
        ).table_valued(*STUDENT_COLUMNS).alias("students")
        row = db.execute(_student_query(students)).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "Student not found")
        result = StudentRead.model_validate(row)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


@router.get("", response_model=StaffStudentPage)
def list_students(
    q: str | None = Query(default=None, max_length=100),
    is_active: bool = True,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(staff_reader),
    db: Session = Depends(get_db),
) -> StaffStudentPage:
    students = func.public.get_students().table_valued(*STUDENT_COLUMNS).alias("students")
    filtered = _student_query(students).where(Account.is_active == is_active)
    if q and q.strip():
        pattern = _literal_pattern(q.strip())
        filtered = filtered.where(or_(
            func.concat_ws(" ", students.c.first_name, students.c.last_name).ilike(
                pattern, escape="\\"
            ),
            Account.email.ilike(pattern, escape="\\"),
            cast(students.c.student_id, String).ilike(pattern, escape="\\"),
        ))
    total = db.scalar(select(func.count()).select_from(
        filtered.with_only_columns(students.c.student_id).order_by(None).subquery()
    ))
    rows = db.execute(filtered.order_by(
        func.lower(students.c.first_name), func.lower(students.c.last_name),
        students.c.student_id,
    ).limit(limit).offset(offset)).mappings().all()
    return StaffStudentPage(items=[StaffStudentRead.model_validate(row) for row in rows],
                            total=total, limit=limit, offset=offset)


@router.get("/{student_id}", response_model=StaffStudentRead)
def get_student(
    student_id: int,
    principal: Principal = Depends(staff_reader),
    db: Session = Depends(get_db),
) -> StaffStudentRead:
    students = func.public.get_student(student_id).table_valued(
        *STUDENT_COLUMNS
    ).alias("students")
    row = db.execute(_student_query(students)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Student not found")
    return StaffStudentRead.model_validate(row)
