"""Authenticated catalog reads backed by the approved PostgreSQL routines."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_roles
from app.db.session import get_db
from app.schemas.book import BookPage, BookRead


router = APIRouter(prefix="/books", tags=["books"])
reader = require_roles("Student", "Librarian", "Superlibrarian")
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
