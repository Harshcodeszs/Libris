"""Authenticated catalog reads backed by the approved PostgreSQL routines."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_roles, verify_origin
from app.db.session import get_db
from app.models.book import Book
from app.models.borrow import Borrow
from app.schemas.book import BookCreateIn, BookPage, BookRead, BookUpdateIn
from app.services.sessions import require_csrf


router = APIRouter(prefix="/books", tags=["books"])
reader = require_roles("Student", "Librarian", "Superlibrarian")
writer = require_roles("Librarian", "Superlibrarian")
BOOK_COLUMNS = ("book_id", "title", "author", "category", "status", "created_at", "deleted_at")


def _literal_pattern(term: str) -> str:
    """Treat search wildcards as text, not SQL LIKE operators."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get("", response_model=BookPage)
def list_books(
    q: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=100),
    status: Literal["Available", "Borrowed", "Lost", "Damaged"] | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(reader),
    db: Session = Depends(get_db),
) -> BookPage:
    books = func.public.get_books().table_valued(*BOOK_COLUMNS).alias("books")
    filtered = select(
        books.c.book_id, books.c.title, books.c.author, books.c.category,
        books.c.status, books.c.created_at,
    ).where(books.c.deleted_at.is_(None))
    if q and q.strip():
        pattern = _literal_pattern(q.strip())
        filtered = filtered.where(or_(
            books.c.title.ilike(pattern, escape="\\"),
            books.c.author.ilike(pattern, escape="\\"),
            books.c.category.ilike(pattern, escape="\\"),
        ))
    if category is not None:
        filtered = filtered.where(books.c.category == category)
    if status is not None:
        filtered = filtered.where(books.c.status == status)
    total = db.scalar(select(func.count()).select_from(filtered.subquery()))
    rows = db.execute(
        filtered.order_by(func.lower(books.c.title), books.c.book_id).limit(limit).offset(offset)
    ).mappings().all()
    return BookPage(items=[BookRead.model_validate(row) for row in rows],
                    total=total, limit=limit, offset=offset)


@router.get("/{book_id}", response_model=BookRead)
def get_book(
    book_id: int,
    principal: Principal = Depends(reader),
    db: Session = Depends(get_db),
) -> BookRead:
    books = func.public.get_book(book_id).table_valued(*BOOK_COLUMNS).alias("books")
    row = db.execute(
        select(
            books.c.book_id, books.c.title, books.c.author, books.c.category,
            books.c.status, books.c.created_at,
        ).where(books.c.deleted_at.is_(None))
    ).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Book not found")
    return BookRead.model_validate(row)


def _record_conflict(db: Session, error: IntegrityError) -> None:
    """Translate only the known catalog uniqueness constraint."""
    db.rollback()
    if (getattr(error.orig, "sqlstate", None) == "23505"
            and getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            == "uq_book_active_title_author"):
        raise HTTPException(409, "An active copy with this title and author already exists") from None
    raise error


def _written_book(db: Session, book_id: int) -> BookRead:
    row = db.execute(select(
        Book.book_id, Book.title, Book.author, Book.category, Book.status, Book.created_at,
    ).where(Book.book_id == book_id, Book.deleted_at.is_(None))).mappings().one()
    return BookRead.model_validate(row)


def _locked_book(db: Session, book_id: int):
    # FOR UPDATE conflicts with the FK key-share lock taken by new Borrow rows.
    # Borrow inserts cannot race between the guard and our commit.
    row = db.execute(select(
        Book.book_id, Book.status,
    ).where(Book.book_id == book_id, Book.deleted_at.is_(None))
        .with_for_update(of=Book)).one_or_none()
    if row is None:
        raise HTTPException(404, "Book not found")
    return row


def _require_no_open_borrows(db: Session, book_id: int) -> None:
    open_borrow = db.scalar(select(Borrow.borrow_id).where(
        Borrow.book_id == book_id, Borrow.status.in_(("pending", "active"))
    ).limit(1))
    if open_borrow is not None:
        raise HTTPException(409, "Resolve pending requests or active loans first")


@router.post("", response_model=BookRead, status_code=201)
def create_book(
    data: BookCreateIn,
    principal: Principal = Depends(writer),
    _: None = Depends(require_csrf),
    origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> BookRead:
    try:
        book_id = db.scalar(select(func.public.create_book(
            data.title, data.author, data.category,
        )))
        if data.status != "Available":
            db.execute(select(func.public.set_book_status(
                book_id, cast(data.status, String(20)),
            )))
        result = _written_book(db, book_id)
        db.commit()
        return result
    except IntegrityError as error:
        _record_conflict(db, error)
    except Exception:
        db.rollback()
        raise


@router.put("/{book_id}", response_model=BookRead)
def update_book(
    data: BookUpdateIn,
    book_id: int = Path(ge=1),
    principal: Principal = Depends(writer),
    _: None = Depends(require_csrf),
    origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> BookRead:
    try:
        current = _locked_book(db, book_id)
        new_status = data.status if data.status is not None else current.status
        if new_status == "Borrowed" and current.status != "Borrowed":
            raise HTTPException(422, "Catalog management cannot assign Borrowed")
        if new_status != current.status:
            _require_no_open_borrows(db, book_id)
        db.execute(select(func.public.update_book_details(
            book_id, data.title, data.author, data.category,
        )))
        if new_status != current.status:
            db.execute(select(func.public.set_book_status(
                book_id, cast(new_status, String(20)),
            )))
        result = _written_book(db, book_id)
        db.commit()
        return result
    except IntegrityError as error:
        _record_conflict(db, error)
    except Exception:
        db.rollback()
        raise


@router.delete("/{book_id}", status_code=204)
def delete_book(
    book_id: int = Path(ge=1),
    principal: Principal = Depends(writer),
    _: None = Depends(require_csrf),
    origin: None = Depends(verify_origin),
    db: Session = Depends(get_db),
) -> Response:
    try:
        _locked_book(db, book_id)
        _require_no_open_borrows(db, book_id)
        db.execute(select(func.public.soft_delete_book(book_id)))
        db.commit()
    except IntegrityError as error:
        _record_conflict(db, error)
    except Exception:
        db.rollback()
        raise
    return Response(status_code=204)
