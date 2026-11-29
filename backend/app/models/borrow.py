from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, String, Text
from sqlalchemy import func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Borrow(Base):
    __tablename__ = "borrow"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'active', 'returned', 'rejected', 'cancelled')"),
        CheckConstraint(
            "(due_date IS NULL OR borrow_date IS NULL OR due_date > borrow_date) AND "
            "(return_date IS NULL OR borrow_date IS NULL OR return_date >= borrow_date)",
            name="borrow_dates_order",
        ),
        CheckConstraint(
            "status <> 'active' OR (borrow_date IS NOT NULL AND approved_date IS NOT NULL "
            "AND due_date IS NOT NULL AND processed_by_id IS NOT NULL)",
            name="active_borrow_required_fields",
        ),
        CheckConstraint(
            "status <> 'returned' OR (borrow_date IS NOT NULL AND due_date IS NOT NULL "
            "AND return_date IS NOT NULL)",
            name="returned_borrow_required_fields",
        ),
        CheckConstraint(
            "status <> 'rejected' OR rejected_date IS NOT NULL",
            name="rejected_borrow_required_fields",
        ),
        CheckConstraint(
            "status <> 'cancelled' OR cancelled_date IS NOT NULL",
            name="cancelled_borrow_required_fields",
        ),
        Index(
            "uq_borrow_one_active_per_book",
            "book_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("idx_borrow_student_status", "student_id", "status"),
        Index("idx_borrow_book_status", "book_id", "status"),
        Index("idx_borrow_pending", "request_date", postgresql_where=text("status = 'pending'")),
        Index("idx_borrow_due", "due_date", postgresql_where=text("status = 'active'")),
        Index("idx_borrow_processed_by", "processed_by_id"),
        {"schema": "public"},
    )

    borrow_id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    student_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("public.student.student_id", ondelete="RESTRICT"), nullable=False
    )
    book_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("public.book.book_id", ondelete="RESTRICT"), nullable=False
    )
    processed_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("public.librarian.librarian_id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pending'"))
    request_date: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    borrow_date: Mapped[object | None] = mapped_column(DateTime(timezone=True))
    approved_date: Mapped[object | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[object | None] = mapped_column(DateTime(timezone=True))
    return_date: Mapped[object | None] = mapped_column(DateTime(timezone=True))
    rejected_date: Mapped[object | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    cancelled_date: Mapped[object | None] = mapped_column(DateTime(timezone=True))
