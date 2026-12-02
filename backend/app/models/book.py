from sqlalchemy import CheckConstraint, DateTime, Identity, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Book(Base):
    __tablename__ = "book"
    __table_args__ = (
        CheckConstraint("status IN ('Available', 'Borrowed', 'Lost', 'Damaged')"),
        Index(
            "uq_book_active_title_author",
            func.lower(func.btrim(text("title"))),
            func.lower(func.btrim(text("author"))),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        {"schema": "public"},
    )

    book_id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'Available'")
    )
    created_at: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[object | None] = mapped_column(DateTime(timezone=True))
