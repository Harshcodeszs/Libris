from functools import lru_cache
import re
from typing import Literal
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from cryptography.fernet import Fernet


BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE, extra="ignore", hide_input_in_errors=True
    )

    database_url: str = Field(repr=False)

    @field_validator("database_url")
    @classmethod
    def require_psycopg_postgres(cls, value: str) -> str:
        try:
            url = make_url(value)
        except ArgumentError as exc:
            raise ValueError("DATABASE_URL must be a PostgreSQL URL") from exc
        if url.drivername != "postgresql+psycopg" or not url.database:
            raise ValueError("DATABASE_URL must use postgresql+psycopg and name a database")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


class AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE, extra="ignore", hide_input_in_errors=True
    )

    jwt_secret: str = Field(repr=False, min_length=32)
    mfa_encryption_key: str = Field(repr=False)
    allowed_origin: str = "http://localhost:5173"
    cookie_secure: bool = False

    @field_validator("mfa_encryption_key")
    @classmethod
    def require_fernet_key(cls, value: str) -> str:
        try:
            Fernet(value.encode())
        except (ValueError, TypeError) as exc:
            raise ValueError("MFA_ENCRYPTION_KEY must be a Fernet key") from exc
        return value


@lru_cache
def get_auth_settings() -> AuthSettings:
    return AuthSettings()


class EmailSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE, extra="ignore", hide_input_in_errors=True
    )

    email_provider: Literal["local", "resend"] = "local"
    resend_api_key: SecretStr | None = Field(default=None, repr=False)
    email_from: str | None = None
    email_link_base_url: str | None = None

    @model_validator(mode="after")
    def validate_resend(self) -> "EmailSettings":
        if self.email_provider != "resend":
            return self
        if not self.resend_api_key or not self.resend_api_key.get_secret_value().strip():
            raise ValueError("Resend requires RESEND_API_KEY")
        address = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
        if not self.email_from or not (
            re.fullmatch(address, self.email_from)
            or re.fullmatch(rf"[^<>\r\n]+ <{address}>", self.email_from)
        ):
            raise ValueError("Resend requires a valid EMAIL_FROM")
        if not self.email_link_base_url:
            raise ValueError("Resend requires EMAIL_LINK_BASE_URL")
        url = urlsplit(self.email_link_base_url)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", url.netloc)
                or url.query or url.fragment or url.path not in ("", "/")):
            raise ValueError("EMAIL_LINK_BASE_URL must be an HTTPS origin")
        try:
            url.port
        except ValueError:
            raise ValueError("EMAIL_LINK_BASE_URL must have a valid port") from None
        return self


@lru_cache
def get_email_settings() -> EmailSettings:
    return EmailSettings()
