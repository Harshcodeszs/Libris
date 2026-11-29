from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, Integer, String, Text, func
from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AuthToken(Base):
    __tablename__ = "auth_token"
    __table_args__ = (
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'"),
        CheckConstraint("token_type IN ('email_verification', 'password_reset')"),
        CheckConstraint("expires_at > created_at"),
        CheckConstraint("used_at IS NULL OR (used_at >= created_at AND used_at < expires_at)"),
        Index("idx_auth_token_account_type", "account_id", "token_type"),
        {"schema": "public"},
    )

    token_id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("public.account.account_id", ondelete="RESTRICT"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    token_type: Mapped[str] = mapped_column(String(30), nullable=False)
    expires_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[object | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
