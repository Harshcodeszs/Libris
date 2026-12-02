"""Recorded Fine reads and separately computed, read-only overdue estimates."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import Date, Integer, Numeric, String, case, cast, exists, func, literal, or_, select
from sqlalchemy.orm import Session, aliased

from app.api.deps import Principal, require_roles, verify_origin
from app.db.session import get_db
from app.models.account import Account
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.models.librarian import Librarian
from app.models.student import Student
from app.schemas.fine import (
    EstimatePage, FineIssueIn, FinePage, FineRead, FineSettlementIn,
    StaffEstimatePage, StaffFinePage, StaffFineRead,
)
from app.services import fines as fine_writes
from app.services.sessions import require_csrf


router = APIRouter(prefix="/fines", tags=["fines"])
student_reader = require_roles("Student")
staff_reader = require_roles("Librarian", "Superlibrarian")
all_reader = require_roles("Student", "Librarian", "Superlibrarian")
FineStatus = Literal["unpaid", "paid", "waived"]
FineReason = Literal["Overdue", "Damaged", "Lost"]
RATE = Decimal("5.00")
MANILA = ZoneInfo("Asia/Manila")
FINE_COLUMNS = (
    "fine_id", "borrow_id", "student_id", "settled_by", "amount",
    "reason", "status", "issued_date", "paid_date", "waived_date",
)


def _literal_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _manila_overdue_days(due: datetime, now: datetime) -> int:
    return max(0, (now.astimezone(MANILA).date() - due.astimezone(MANILA).date()).days)


def _staff_view(row, prefix: str):
    if row[f"{prefix}_id"] is None:
        return None
    return {
        "librarian_id": row[f"{prefix}_id"],
        "first_name": row[f"{prefix}_first_name"],
        "last_name": row[f"{prefix}_last_name"],
        "role": row[f"{prefix}_role"],
        "is_deleted": row[f"{prefix}_is_deleted"],
    }


def _book_view(row):
    if row["book_id"] is None:
        return None
    return {
        "book_id": row["book_id"], "title": row["book_title"],
        "author": row["book_author"], "is_deleted": row["book_is_deleted"],
    }


def _student_view(row, staff: bool):
    student = {
        "student_id": row["student_id"], "first_name": row["student_first_name"],
        "last_name": row["student_last_name"],
    }
    if staff:
        student["email"] = row["student_email"]
    return student


def _fine_query(fines):
    processor = aliased(Librarian, name="processor")
    settler = aliased(Librarian, name="settler")
    return select(
        *(fines.c[name] for name in FINE_COLUMNS),
        Student.first_name.label("student_first_name"),
        Student.last_name.label("student_last_name"),
        Account.email.label("student_email"),
        Borrow.status.label("borrow_status"),
        Borrow.due_date.label("borrow_due_date"),
        Borrow.return_date.label("borrow_return_date"),
        Book.book_id.label("book_id"), Book.title.label("book_title"),
        Book.author.label("book_author"),
        Book.deleted_at.is_not(None).label("book_is_deleted"),
        processor.librarian_id.label("processor_id"),
        processor.first_name.label("processor_first_name"),
        processor.last_name.label("processor_last_name"),
        processor.role.label("processor_role"),
        processor.deleted_at.is_not(None).label("processor_is_deleted"),
        settler.librarian_id.label("settler_id"),
        settler.first_name.label("settler_first_name"),
        settler.last_name.label("settler_last_name"),
        settler.role.label("settler_role"),
        settler.deleted_at.is_not(None).label("settler_is_deleted"),
    ).select_from(
        fines.join(Student, fines.c.student_id == Student.student_id)
        .join(Account, Student.account_id == Account.account_id)
        .outerjoin(Borrow, fines.c.borrow_id == Borrow.borrow_id)
        .outerjoin(Book, Borrow.book_id == Book.book_id)
        .outerjoin(processor, Borrow.processed_by_id == processor.librarian_id)
        .outerjoin(settler, fines.c.settled_by == settler.librarian_id)
    )


def _fine_view(row, *, staff: bool):
    data = {field: row[field] for field in FINE_COLUMNS}
    data["amount"] = f"{row['amount']:.2f}"
    data["student"] = _student_view(row, staff)
    data["borrow"] = (
        {
            "borrow_id": row["borrow_id"], "status": row["borrow_status"],
            "due_date": row["borrow_due_date"], "return_date": row["borrow_return_date"],
            "processor": _staff_view(row, "processor"),
        }
        if row["borrow_id"] is not None else None
    )
    data["book"] = _book_view(row)
    data["settled_by_librarian"] = _staff_view(row, "settler")
    return (StaffFineRead if staff else FineRead).model_validate(data)


def _recorded_totals(db, student_id, *, staff):
    def amount(status):
        return func.coalesce(func.sum(case(
            (Fine.status == status, Fine.amount), else_=Decimal("0.00")
        )), Decimal("0.00")).label(status)

    def count(status):
        return func.count(Fine.fine_id).filter(Fine.status == status).label(
            f"{status}_count"
        )

    query = select(
        *(amount(status) for status in ("unpaid", "paid", "waived")),
        *(count(status) for status in ("unpaid", "paid", "waived")),
    )
    if student_id is not None:
        query = query.where(Fine.student_id == student_id)
    if not staff:
        query = query.where(or_(
            Fine.borrow_id.is_(None),
            exists(select(Borrow.borrow_id).where(
                Borrow.borrow_id == Fine.borrow_id,
                Borrow.student_id == Fine.student_id,
            )),
        ))
    row = db.execute(query).mappings().one()
    return {
        **{status: f"{row[status]:.2f}" for status in ("unpaid", "paid", "waived")},
        **{f"{status}_count": row[f"{status}_count"]
           for status in ("unpaid", "paid", "waived")},
    }


def _fine_filters(query, fines, q, status, reason, *, staff, student_id=None):
    if student_id is not None:
        query = query.where(fines.c.student_id == student_id)
    if not staff:
        query = query.where(or_(
            fines.c.borrow_id.is_(None),
            Borrow.student_id == fines.c.student_id,
        ))
    if status is not None:
        query = query.where(fines.c.status == status)
    if reason is not None:
        query = query.where(fines.c.reason == reason)
    if q and q.strip():
        pattern = _literal_pattern(q.strip())
        matches = [
            fines.c.reason.ilike(pattern, escape="\\"),
            Book.title.ilike(pattern, escape="\\"),
            cast(fines.c.fine_id, String).ilike(pattern, escape="\\"),
            cast(fines.c.borrow_id, String).ilike(pattern, escape="\\"),
        ]
        if staff:
            matches.extend((
                func.concat_ws(" ", Student.first_name, Student.last_name).ilike(
                    pattern, escape="\\"
                ),
                Account.email.ilike(pattern, escape="\\"),
                cast(fines.c.student_id, String).ilike(pattern, escape="\\"),
            ))
        query = query.where(or_(*matches))
    return query


def _fine_page(db, fines, q, status, reason, student_id, limit, offset, *, staff):
    filtered = _fine_filters(_fine_query(fines), fines, q, status, reason,
                             staff=staff, student_id=student_id)
    total = db.scalar(select(func.count()).select_from(
        filtered.with_only_columns(fines.c.fine_id).order_by(None).subquery()
    ))
    rows = db.execute(filtered.order_by(
        fines.c.issued_date.desc(), fines.c.fine_id.desc(),
    ).limit(limit).offset(offset)).mappings().all()
    model = StaffFinePage if staff else FinePage
    return model(items=[_fine_view(row, staff=staff) for row in rows],
                 total=total, limit=limit, offset=offset,
                 recorded_totals=_recorded_totals(db, student_id, staff=staff))


def _estimate_query(as_of_date):
    processor = aliased(Librarian, name="estimate_processor")
    due_local = cast(func.timezone("Asia/Manila", Borrow.due_date), Date)
    days_late = cast(literal(as_of_date, type_=Date) - due_local, Integer)
    query = select(
        Borrow.borrow_id.label("borrow_id"), Borrow.status.label("borrow_status"),
        Borrow.due_date.label("borrow_due_date"),
        Borrow.return_date.label("borrow_return_date"),
        Borrow.student_id.label("student_id"),
        Student.first_name.label("student_first_name"),
        Student.last_name.label("student_last_name"),
        Account.email.label("student_email"),
        Book.book_id.label("book_id"), Book.title.label("book_title"),
        Book.author.label("book_author"),
        Book.deleted_at.is_not(None).label("book_is_deleted"),
        processor.librarian_id.label("processor_id"),
        processor.first_name.label("processor_first_name"),
        processor.last_name.label("processor_last_name"),
        processor.role.label("processor_role"),
        processor.deleted_at.is_not(None).label("processor_is_deleted"),
        days_late.label("days_late"),
    ).select_from(
        Borrow.__table__.join(Student, Borrow.student_id == Student.student_id)
        .join(Account, Student.account_id == Account.account_id)
        .join(Book, Borrow.book_id == Book.book_id)
        .outerjoin(processor, Borrow.processed_by_id == processor.librarian_id)
    ).where(
        Borrow.status == "active", Borrow.return_date.is_(None),
        Borrow.due_date.is_not(None), due_local < as_of_date,
        ~exists(select(Fine.fine_id).where(
            Fine.borrow_id == Borrow.borrow_id, Fine.reason == "Overdue",
        )),
    )
    return query, days_late


def _estimate_page(db, *, student_id, staff, limit, offset):
    now = datetime.now(timezone.utc)
    as_of_date = now.astimezone(MANILA).date()
    filtered, days_late = _estimate_query(as_of_date)
    if student_id is not None:
        filtered = filtered.where(Borrow.student_id == student_id)
    subquery = filtered.with_only_columns(days_late.label("days_late")).order_by(None).subquery()
    totals = db.execute(select(
        func.count().label("total"),
        func.coalesce(
            func.sum(subquery.c.days_late) * literal(RATE, type_=Numeric(10, 2)),
            Decimal("0.00"),
        ).label("estimated_total"),
    ).select_from(subquery)).mappings().one()
    rows = db.execute(filtered.order_by(
        Borrow.due_date.asc(), Borrow.borrow_id.asc(),
    ).limit(limit).offset(offset)).mappings().all()
    items = []
    for row in rows:
        days_late = _manila_overdue_days(row["borrow_due_date"], now)
        items.append({
            "borrow": {
                "borrow_id": row["borrow_id"], "status": row["borrow_status"],
                "due_date": row["borrow_due_date"], "return_date": row["borrow_return_date"],
                "processor": _staff_view(row, "processor"),
            },
            "student": _student_view(row, staff),
            "book": _book_view(row),
            "due_date": row["borrow_due_date"], "as_of_date": as_of_date,
            "days_late": days_late, "daily_rate": "5.00",
            "estimated_amount": f"{days_late * RATE:.2f}",
        })
    model = StaffEstimatePage if staff else EstimatePage
    return model(items=items, total=totals["total"], limit=limit, offset=offset,
                 as_of_date=as_of_date,
                 estimated_total=f"{totals['estimated_total']:.2f}")


# Static paths must precede /{fine_id}.
@router.get("/mine/overdue-estimates", response_model=EstimatePage)
def list_my_overdue_estimates(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(student_reader),
    db: Session = Depends(get_db),
) -> EstimatePage:
    return _estimate_page(db, student_id=principal.profile.student_id,
                          staff=False, limit=limit, offset=offset)


@router.get("/overdue-estimates", response_model=StaffEstimatePage)
def list_staff_overdue_estimates(
    student_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(staff_reader),
    db: Session = Depends(get_db),
) -> StaffEstimatePage:
    return _estimate_page(db, student_id=student_id, staff=True, limit=limit, offset=offset)


@router.get("/mine", response_model=FinePage)
def list_my_fines(
    q: str | None = Query(default=None, max_length=100),
    status: FineStatus | None = None,
    reason: FineReason | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(student_reader),
    db: Session = Depends(get_db),
) -> FinePage:
    fines = func.public.get_student_fines(principal.profile.student_id).table_valued(
        *FINE_COLUMNS
    ).alias("fines")
    return _fine_page(db, fines, q, status, reason, principal.profile.student_id,
                      limit, offset, staff=False)


@router.get("", response_model=StaffFinePage)
def list_fines(
    q: str | None = Query(default=None, max_length=100),
    status: FineStatus | None = None,
    reason: FineReason | None = None,
    student_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(staff_reader),
    db: Session = Depends(get_db),
) -> StaffFinePage:
    fines = func.public.get_fines().table_valued(*FINE_COLUMNS).alias("fines")
    return _fine_page(db, fines, q, status, reason, student_id,
                      limit, offset, staff=True)


@router.get("/{fine_id}", response_model=StaffFineRead | FineRead)
def get_fine(
    fine_id: int,
    principal: Principal = Depends(all_reader),
    db: Session = Depends(get_db),
) -> StaffFineRead | FineRead:
    fines = func.public.get_fine(fine_id).table_valued(*FINE_COLUMNS).alias("fines")
    staff = principal.role != "Student"
    query = _fine_query(fines)
    if not staff:
        query = query.where(
            fines.c.student_id == principal.profile.student_id,
            or_(fines.c.borrow_id.is_(None), Borrow.student_id == fines.c.student_id),
        )
    row = db.execute(query).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Fine not found")
    return _fine_view(row, staff=staff)


def _written_fine(db: Session, fine_id: int) -> StaffFineRead:
    fines = func.public.get_fine(fine_id).table_valued(*FINE_COLUMNS).alias("fines")
    row = db.execute(_fine_query(fines)).mappings().one()
    return _fine_view(row, staff=True)


@router.post("", response_model=StaffFineRead, status_code=201)
def issue_fine(
    data: FineIssueIn, principal: Principal = Depends(staff_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffFineRead:
    return _written_fine(db, fine_writes.issue(
        db, data.student_id, data.borrow_id, data.reason, Decimal(data.amount),
    ))


@router.post("/{fine_id}/pay", response_model=StaffFineRead)
def pay_fine(
    data: FineSettlementIn | None = None, fine_id: int = Path(ge=1),
    principal: Principal = Depends(staff_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffFineRead:
    return _written_fine(db, fine_writes.settle(
        db, fine_id, principal.profile.librarian_id, waive=False,
    ))


@router.post("/{fine_id}/waive", response_model=StaffFineRead)
def waive_fine(
    data: FineSettlementIn | None = None, fine_id: int = Path(ge=1),
    principal: Principal = Depends(staff_reader),
    _: None = Depends(require_csrf), origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> StaffFineRead:
    return _written_fine(db, fine_writes.settle(
        db, fine_id, principal.profile.librarian_id, waive=True,
    ))
