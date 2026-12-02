"""Staff fine writes using the approved routines and Borrowing lock order."""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.book import Book
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.services.borrows import _student


MANILA = ZoneInfo("Asia/Manila")


def _book_and_borrow(db: Session, borrow_id: int, student_id: int):
    """Student lock is held; then lock Book and Borrow, including deleted Book history."""
    locator = db.execute(select(Borrow.book_id, Borrow.student_id).where(
        Borrow.borrow_id == borrow_id,
    )).one_or_none()
    if locator is None:
        raise HTTPException(404, "Borrow not found")
    if locator.student_id != student_id:
        raise HTTPException(409, "Borrow does not belong to student")
    db.execute(select(Book.book_id).where(
        Book.book_id == locator.book_id,
    ).with_for_update(of=Book)).one()
    row = db.execute(select(Borrow.student_id, Borrow.status).where(
        Borrow.borrow_id == borrow_id,
    ).with_for_update(of=Borrow)).one()
    if row.student_id != student_id:
        raise HTTPException(409, "Borrow does not belong to student")
    return row


def _transaction(db: Session, action):
    try:
        fine_id = action()
        db.commit()
        return fine_id
    except IntegrityError as error:
        db.rollback()
        if (getattr(error.orig, "sqlstate", None) == "23505"
                and getattr(getattr(error.orig, "diag", None), "constraint_name", None)
                == "uq_fine_one_overdue_per_borrow"):
            raise HTTPException(409, "Overdue fine already exists") from None
        raise
    except Exception:
        db.rollback()
        raise


def issue(db: Session, student_id: int, borrow_id: int | None, reason: str,
          amount: Decimal) -> int:
    def action():
        _student(db, student_id, eligible=False)
        if borrow_id is not None:
            row = _book_and_borrow(db, borrow_id, student_id)
            if row.status not in ("active", "returned"):
                raise HTTPException(409, "Only active or returned loans can be fined")
            if reason == "Lost" and row.status == "active":
                raise HTTPException(409, "Resolve the active lost loan before issuing a Lost fine")
        elif reason == "Lost" and db.scalar(select(exists().where(
            Borrow.student_id == student_id, Borrow.status == "active",
        ))):
            raise HTTPException(409, "Cannot issue standalone Lost fine with active loans")
        fine_id = db.scalar(select(func.public.create_fine(
            borrow_id, student_id, amount, reason,
        )))
        db.execute(update(Fine).where(Fine.fine_id == fine_id).values(
            issued_date=datetime.now(MANILA).date(),
        ))
        return fine_id
    return _transaction(db, action)


def settle(db: Session, fine_id: int, staff_id: int, *, waive: bool) -> int:
    def action():
        locator = db.execute(select(Fine.student_id, Fine.borrow_id, Fine.reason).where(
            Fine.fine_id == fine_id,
        )).one_or_none()
        if locator is None:
            raise HTTPException(404, "Fine not found")
        _student(db, locator.student_id, eligible=False)
        # Return acquires Book -> Borrow -> Fine. Match that order, so a
        # legacy Overdue fine cannot be settled while its loan still accrues.
        if locator.reason == "Overdue" and locator.borrow_id is not None:
            borrow = _book_and_borrow(db, locator.borrow_id, locator.student_id)
            if borrow.status == "active":
                raise HTTPException(409, "Return the overdue loan before settlement")
        row = db.execute(select(Fine.status).where(
            Fine.fine_id == fine_id,
        ).with_for_update(of=Fine)).one()
        if row.status != "unpaid":
            raise HTTPException(409, "Only unpaid fines can be settled")
        today = datetime.now(MANILA).date()
        routine = func.public.waive_fine if waive else func.public.pay_fine
        db.execute(select(routine(fine_id, staff_id, today)))
        return fine_id
    return _transaction(db, action)
