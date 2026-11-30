from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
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
