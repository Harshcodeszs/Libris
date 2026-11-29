from importlib import import_module

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable


def test_health_endpoint_needs_no_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from app.main import app

    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_configuration_accepts_local_postgres_and_hides_credentials():
    from app.core.config import Settings

    settings = Settings(
        database_url="postgresql+psycopg://reader:secret@localhost:5432/lblms",
        _env_file=None,
    )
    assert settings.database_url.startswith("postgresql+psycopg://")
    assert "secret" not in repr(settings)


@pytest.mark.parametrize(
    "database_url",
    [
        "sqlite:///local.db",
        "postgresql://localhost/lblms",
        "not a database URL",
    ],
)
def test_configuration_rejects_unsupported_database_urls(database_url):
    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(database_url=database_url, _env_file=None)


def test_configuration_requires_database_url(monkeypatch):
    from app.core.config import Settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_configuration_errors_do_not_echo_database_password():
    from app.core.config import Settings

    with pytest.raises(ValidationError) as error:
        Settings(database_url="postgresql+psycopg://reader:supersecret@localhost", _env_file=None)
    assert "supersecret" not in str(error.value)


def test_models_cover_approved_tables_and_auth_session_constraints():
    from app.db.base import Base

    for name in (
        "account",
        "auth_token",
        "auth_session",
        "student",
        "librarian",
        "book",
        "borrow",
        "fine",
    ):
        import_module(f"app.models.{name}")

    assert set(Base.metadata.tables) == {
        f"public.{name}"
        for name in (
            "account",
            "auth_token",
            "auth_session",
            "student",
            "librarian",
            "book",
            "borrow",
            "fine",
        )
    }
    account = Base.metadata.tables["public.account"]
    session = Base.metadata.tables["public.auth_session"]
    assert account.c.account_id.identity.always is True
    student_identity = Base.metadata.tables["public.student"].c.student_id.identity
    librarian_identity = Base.metadata.tables["public.librarian"].c.librarian_id.identity
    assert (student_identity.always, student_identity.start) == (True, 192021)
    assert (librarian_identity.always, librarian_identity.start) == (False, 1209022)
    assert set(session.c.keys()) == {
        "session_id",
        "account_id",
        "created_at",
        "expires_at",
        "revoked_at",
    }
    assert session.c.account_id.nullable is False
    assert next(iter(session.c.account_id.foreign_keys)).target_fullname == "public.account.account_id"
    assert "CHECK (expires_at > created_at)" in str(
        CreateTable(session).compile(dialect=postgresql.dialect())
    )


def test_engine_setup_does_not_create_tables_or_connect():
    from app.core.config import Settings
    from app.db.session import create_db_engine

    engine = create_db_engine(
        Settings(database_url="postgresql+psycopg://reader@localhost:5432/lblms", _env_file=None)
    )
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
    finally:
        engine.dispose()
