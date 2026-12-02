from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, Integer, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Student(Base):
    __tablename__ = "student"
    __table_args__ = (
        CheckConstraint("student_id >= 192021"),
        CheckConstraint("max_loan = 5"),
        {"schema": "public"},
    )

    student_id: Mapped[int] = mapped_column(
        Integer, Identity(always=True, start=192021), primary_key=True
    )
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("public.account.account_id", ondelete="RESTRICT"),
        nullable=False, unique=True
    )
    first_name: Mapped[str] = mapped_column(Text, nullable=False)
    last_name: Mapped[str] = mapped_column(Text, nullable=False)
    contact_number: Mapped[str | None] = mapped_column(Text)
    max_loan: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("5"))
    created_at: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
