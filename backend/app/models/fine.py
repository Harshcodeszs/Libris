from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Identity, Index, Integer, Numeric, String
from sqlalchemy import func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Fine(Base):
    __tablename__ = "fine"
    __table_args__ = (
        CheckConstraint("amount > 0"),
        CheckConstraint("reason IN ('Overdue', 'Damaged', 'Lost')"),
        CheckConstraint("status IN ('unpaid', 'paid', 'waived')"),
        CheckConstraint(
            "(status = 'unpaid' AND paid_date IS NULL AND waived_date IS NULL) OR "
            "(status = 'paid' AND paid_date IS NOT NULL AND waived_date IS NULL) OR "
            "(status = 'waived' AND waived_date IS NOT NULL AND paid_date IS NULL)",
            name="fine_settlement_dates",
        ),
        Index(
            "uq_fine_one_overdue_per_borrow",
            "borrow_id",
            unique=True,
            postgresql_where=text("reason = 'Overdue' AND borrow_id IS NOT NULL"),
        ),
        Index("idx_fine_student_status", "student_id", "status"),
        Index("idx_fine_borrow", "borrow_id"),
        Index("idx_fine_settled_by", "settled_by"),
        {"schema": "public"},
    )

    fine_id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    borrow_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("public.borrow.borrow_id", ondelete="RESTRICT")
    )
    student_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("public.student.student_id", ondelete="RESTRICT"), nullable=False
    )
    settled_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("public.librarian.librarian_id", ondelete="RESTRICT")
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'unpaid'"))
    issued_date: Mapped[object] = mapped_column(Date, nullable=False, server_default=func.current_date())
    paid_date: Mapped[object | None] = mapped_column(Date)
    waived_date: Mapped[object | None] = mapped_column(Date)
