"""Atomic borrowing transitions using the installed PostgreSQL routines."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import Date, String, cast, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.models.student import Student


MANILA = ZoneInfo("Asia/Manila")
COMPETING_REASON = "Copy issued to another borrower"


def due_date(issued: datetime) -> datetime:
    return issued.astimezone(MANILA) + timedelta(days=14)


def overdue_days(due: datetime, returned: datetime) -> int:
    return max(0, (
        returned.astimezone(MANILA).date() - due.astimezone(MANILA).date()
    ).days)


def _student(db: Session, student_id: int, *, eligible: bool = True) -> None:
    """Lock Account then Student; all student-related writes use this order."""
    account_id = db.scalar(select(Student.account_id).where(Student.student_id == student_id))
    if account_id is None:
        raise HTTPException(404, "Student not found")
    account = db.execute(select(
        Account.is_active, Account.email_verified_at, Account.account_type,
    ).where(Account.account_id == account_id).with_for_update(of=Account)).one_or_none()
    student = db.scalar(select(Student.student_id).where(
        Student.student_id == student_id, Student.account_id == account_id,
    ).with_for_update(of=Student))
    if account is None or student is None:
        raise HTTPException(404, "Student not found")
    if eligible and (
        not account.is_active or account.email_verified_at is None
        or account.account_type != "Student"
    ):
        raise HTTPException(409, "Student is not eligible to borrow")


def _book(db: Session, book_id: int, *, available: bool) -> str:
    # Same FOR UPDATE lock as Books Write: prevents catalog status/delete races
    # and conflicts with the FK key-share lock on new Borrow inserts.
    row = db.execute(select(Book.status).where(
        Book.book_id == book_id, Book.deleted_at.is_(None),
    ).with_for_update(of=Book)).one_or_none()
    if row is None:
        raise HTTPException(404, "Book not found")
    if available and row.status != "Available":
        raise HTTPException(409, "Copy is not available")
    return row.status


def _borrow(db: Session, borrow_id: int, *, student_id: int | None = None,
            eligible: bool = False):
    # Unlocked locator only; re-read after locking Account, Student and Book.
    locator = db.execute(select(Borrow.student_id, Borrow.book_id).where(
        Borrow.borrow_id == borrow_id
    )).one_or_none()
    if locator is None or (student_id is not None and locator.student_id != student_id):
        raise HTTPException(404, "Borrow not found")
    _student(db, locator.student_id, eligible=eligible)
    book_status = _book(db, locator.book_id, available=False)
    row = db.execute(select(
        Borrow.student_id, Borrow.book_id, Borrow.status, Borrow.due_date,
        Borrow.borrow_date,
    ).where(Borrow.borrow_id == borrow_id).with_for_update(of=Borrow)).one_or_none()
    if row is None or (student_id is not None and row.student_id != student_id):
        raise HTTPException(404, "Borrow not found")
    return row, book_status


def _borrowing_eligibility(db: Session, student_id: int, now: datetime, *,
                           extra_slot: bool):
    count = db.scalar(select(func.count()).select_from(Borrow).where(
        Borrow.student_id == student_id, Borrow.status.in_(("pending", "active"))
    ))
    if count + int(extra_slot) > 5:
        raise HTTPException(409, "Five pending requests and active loans maximum")
    # Even when an Overdue fine was paid/waived while the loan was still open,
    # the active overdue loan itself remains a borrowing restriction.
    if db.scalar(select(exists().where(
        Fine.student_id == student_id, Fine.status == "unpaid",
    ))):
        raise HTTPException(409, "Unpaid fines block new borrowing")
    if db.scalar(select(exists().where(
        Borrow.student_id == student_id, Borrow.status == "active",
        cast(func.timezone("Asia/Manila", Borrow.due_date), Date) < now.date(),
    ))):
        raise HTTPException(409, "Overdue loans block new borrowing")


def _conflict(db: Session, error: IntegrityError):
    db.rollback()
    name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    if getattr(error.orig, "sqlstate", None) == "23505" and name in {
        "uq_borrow_one_active_per_book", "uq_fine_one_overdue_per_borrow",
    }:
        raise HTTPException(409, "Conflicting loan or overdue fine") from None
    raise error


def _transaction(db: Session, action):
    try:
        borrow_id = action()
        db.commit()
        return borrow_id
    except IntegrityError as error:
        _conflict(db, error)
    except Exception:
        db.rollback()
        raise


def _reject_competitors(db: Session, book_id: int, exclude: int | None, staff_id: int):
    # The book lock prevents other request/issue writes until commit. Acquire
    # Borrow locks in id order; cancel/reject also take the book lock first.
    statement = select(Borrow.borrow_id).where(
        Borrow.book_id == book_id, Borrow.status == "pending",
    ).order_by(Borrow.borrow_id).with_for_update(of=Borrow)
    for pending_id in db.scalars(statement).all():
        if pending_id != exclude:
            db.execute(select(func.public.reject_borrow_request(
                pending_id, staff_id, COMPETING_REASON,
            )))


def request(db: Session, student_id: int, book_id: int) -> int:
    def action():
        _student(db, student_id)
        _book(db, book_id, available=True)
        now = datetime.now(MANILA)
        _borrowing_eligibility(db, student_id, now, extra_slot=True)
        if db.scalar(select(exists().where(
            Borrow.student_id == student_id, Borrow.book_id == book_id,
            Borrow.status == "pending",
        ))):
            raise HTTPException(409, "Request already pending for this copy")
        return db.scalar(select(func.public.create_borrow(student_id, book_id)))
    return _transaction(db, action)


def cancel(db: Session, borrow_id: int, student_id: int) -> int:
    def action():
        row, _ = _borrow(db, borrow_id, student_id=student_id)
        if row.status != "pending":
            raise HTTPException(409, "Request is not pending")
        db.execute(select(func.public.cancel_borrow_request(borrow_id, student_id)))
        return borrow_id
    return _transaction(db, action)


def reject(db: Session, borrow_id: int, staff_id: int, reason: str | None) -> int:
    def action():
        row, _ = _borrow(db, borrow_id)
        if row.status != "pending":
            raise HTTPException(409, "Request is not pending")
        db.execute(select(func.public.reject_borrow_request(borrow_id, staff_id, reason)))
        return borrow_id
    return _transaction(db, action)


def _issue(db: Session, book_id: int, student_id: int, staff_id: int,
           *, pending_id: int | None) -> int:
    def action():
        if pending_id is None:
            _student(db, student_id)
            _book(db, book_id, available=True)
        else:
            row, status = _borrow(db, pending_id, eligible=True)
            if row.student_id != student_id or row.book_id != book_id:
                raise HTTPException(409, "Request changed")
            if row.status != "pending" or status != "Available":
                raise HTTPException(409, "Request or copy is not available")
        now = datetime.now(MANILA)
        _borrowing_eligibility(db, student_id, now, extra_slot=pending_id is None)
        due = due_date(now)
        if pending_id is None:
            issued = func.public.issue_desk_borrow(
                student_id, book_id, staff_id, now, due,
            ).table_valued(*(
                "borrow_id", "student_id", "book_id", "processed_by_id", "status",
                "request_date", "borrow_date", "approved_date", "due_date", "return_date",
                "rejected_date", "rejection_reason", "cancelled_date",
            ))
            borrow_id = db.scalar(select(issued.c.borrow_id))
        else:
            db.execute(select(func.public.approve_borrow_request(
                pending_id, staff_id, now, due,
            )))
            borrow_id = pending_id
        db.execute(select(func.public.set_book_status(book_id, cast("Borrowed", String(20)))))
        _reject_competitors(db, book_id, borrow_id, staff_id)
        return borrow_id
    return _transaction(db, action)


def approve(db: Session, borrow_id: int, staff_id: int) -> int:
    # Locator is never authoritative; _issue rechecks under all locks.
    locator = db.execute(select(Borrow.student_id, Borrow.book_id).where(
        Borrow.borrow_id == borrow_id
    )).one_or_none()
    if locator is None:
        raise HTTPException(404, "Borrow not found")
    return _issue(db, locator.book_id, locator.student_id, staff_id, pending_id=borrow_id)


def desk(db: Session, student_id: int, book_id: int, staff_id: int) -> int:
    return _issue(db, book_id, student_id, staff_id, pending_id=None)


def return_loan(db: Session, borrow_id: int) -> int:
    def action():
        row, book_status = _borrow(db, borrow_id)
        if row.status != "active":
            raise HTTPException(409, "Loan is not active")
        now = datetime.now(MANILA)
        days_late = overdue_days(row.due_date, now)
        if now < row.borrow_date:
            raise HTTPException(409, "Return precedes issuance")
        existing = db.scalar(select(Fine.fine_id).where(
            Fine.borrow_id == borrow_id, Fine.reason == "Overdue",
        ))
        db.execute(select(func.public.return_borrow(borrow_id, now)))
        if book_status == "Borrowed":
            db.execute(select(func.public.set_book_status(
                row.book_id, cast("Available", String(20)),
            )))
        # A pre-existing fine may already be settled; never change its history
        # or issue a second fine. Extra accrued days remain a known limitation.
        if days_late and existing is None:
            fine_id = db.scalar(select(func.public.create_fine(
                borrow_id, row.student_id, days_late * 5, "Overdue",
            )))
            db.execute(update(Fine).where(Fine.fine_id == fine_id).values(
                issued_date=now.date(),
            ))
        return borrow_id
    return _transaction(db, action)
