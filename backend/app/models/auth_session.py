from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AuthSession(Base):
    __tablename__ = "auth_session"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="auth_session_valid_expiry"),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at", name="auth_session_valid_revocation"
        ),
        Index(
            "idx_auth_session_account_active",
            "account_id",
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("idx_auth_session_expires_at", "expires_at"),
        {"schema": "public"},
    )

    session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("public.account.account_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_activity_at: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[object | None] = mapped_column(DateTime(timezone=True))
