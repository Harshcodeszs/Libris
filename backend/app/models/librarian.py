from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, String, Text
from sqlalchemy import func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Librarian(Base):
    __tablename__ = "librarian"
    __table_args__ = (
        CheckConstraint("role IN ('Librarian', 'Superlibrarian')"),
        CheckConstraint(
            "(role = 'Superlibrarian' AND librarian_id = 1209021) OR "
            "(role = 'Librarian' AND librarian_id >= 1209022)",
            name="librarian_role_id_check",
        ),
        Index(
            "uq_one_superlibrarian_profile",
            "role",
            unique=True,
            postgresql_where=text("role = 'Superlibrarian' AND deleted_at IS NULL"),
        ),
        {"schema": "public"},
    )

    librarian_id: Mapped[int] = mapped_column(
        Integer, Identity(always=False, start=1209022), primary_key=True
    )
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("public.account.account_id", ondelete="RESTRICT"),
        nullable=False, unique=True
    )
    first_name: Mapped[str] = mapped_column(Text, nullable=False)
    last_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[object | None] = mapped_column(DateTime(timezone=True))
