from importlib import import_module
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable


def test_configuration_uses_backend_env_path_instead_of_working_directory():
    from app.core import config

    expected = Path(config.__file__).resolve().parents[2] / ".env"
    assert config.Settings.model_config["env_file"] == expected
    assert config.AuthSettings.model_config["env_file"] == expected


def test_configuration_loads_local_env_file_from_another_working_directory(
    monkeypatch, tmp_path
):
    from app.core.config import AuthSettings, Settings

    key = Fernet.generate_key().decode()
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DATABASE_URL=postgresql+psycopg://reader@localhost:5432/lblms\n"
        f"JWT_SECRET={'j' * 48}\n"
        f"MFA_ENCRYPTION_KEY={key}\n"
        "ALLOWED_ORIGIN=http://localhost:5200\n"
        "COOKIE_SECURE=true\n",
        encoding="utf-8",
    )
    for name in ("DATABASE_URL", "JWT_SECRET", "MFA_ENCRYPTION_KEY", "ALLOWED_ORIGIN", "COOKIE_SECURE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(Settings, "model_config", Settings.model_config | {"env_file": env_file})
    monkeypatch.setattr(AuthSettings, "model_config", AuthSettings.model_config | {"env_file": env_file})
    other_directory = tmp_path / "other"
    other_directory.mkdir()
    monkeypatch.chdir(other_directory)

    assert Settings().database_url == "postgresql+psycopg://reader@localhost:5432/lblms"
    auth = AuthSettings()
    assert auth.jwt_secret == "j" * 48
    assert auth.mfa_encryption_key == key
    assert auth.allowed_origin == "http://localhost:5200"
    assert auth.cookie_secure is True


def test_environment_overrides_local_file_without_changing_it(monkeypatch, tmp_path):
    from app.core.config import AuthSettings, Settings

    file_key = Fernet.generate_key().decode()
    process_key = Fernet.generate_key().decode()
    env_file = tmp_path / ".env"
    original = (
        "DATABASE_URL=postgresql+psycopg://file@localhost:5432/lblms\n"
        f"JWT_SECRET={'f' * 48}\n"
        f"MFA_ENCRYPTION_KEY={file_key}\n"
    )
    env_file.write_text(original, encoding="utf-8")
    monkeypatch.setattr(Settings, "model_config", Settings.model_config | {"env_file": env_file})
    monkeypatch.setattr(AuthSettings, "model_config", AuthSettings.model_config | {"env_file": env_file})
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://process@localhost:5432/lblms")
    monkeypatch.setenv("JWT_SECRET", "p" * 48)
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", process_key)

    assert Settings().database_url == "postgresql+psycopg://process@localhost:5432/lblms"
    assert AuthSettings().jwt_secret == "p" * 48
    assert AuthSettings().mfa_encryption_key == process_key
    assert env_file.read_text(encoding="utf-8") == original


def test_invalid_mfa_key_in_local_file_is_rejected_without_echoing_it(monkeypatch, tmp_path):
    from app.core.config import AuthSettings

    env_file = tmp_path / ".env"
    env_file.write_text(f"JWT_SECRET={'j' * 48}\nMFA_ENCRYPTION_KEY=invalid-local-key\n", encoding="utf-8")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("MFA_ENCRYPTION_KEY", raising=False)
    monkeypatch.setattr(AuthSettings, "model_config", AuthSettings.model_config | {"env_file": env_file})

    with pytest.raises(ValidationError) as error:
        AuthSettings()
    assert "invalid-local-key" not in str(error.value)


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
        "last_activity_at",
        "expires_at",
        "revoked_at",
    }
    assert session.c.account_id.nullable is False
    assert session.c.last_activity_at.nullable is False
    assert session.c.last_activity_at.server_default is not None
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
