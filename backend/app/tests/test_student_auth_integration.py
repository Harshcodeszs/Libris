"""Guarded Student registration and verification flows against Libris_Test only."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.api import deps
from app.api.routes import auth
from app.core.config import AuthSettings, get_auth_settings
from app.core.security import token_digest, verify_password
from app.db.session import get_db
from app.main import app
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.models.auth_token import AuthToken
from app.models.student import Student
from app.services.accounts import AuthThrottle
from app.services.email import LocalEmailSender, get_email_sender

ORIGIN = {"Origin": "http://localhost:5173"}
PASSWORD = "StudentPass123"


def require_student_routine(connection):
    """Registration needs the owner's already-installed routine; never install it here."""
    routine = connection.exec_driver_sql(
        "SELECT to_regprocedure('public.create_student(integer,text,text,text)')"
    ).scalar_one()
    if routine is None:
        raise RuntimeError("Libris_Test requires public.create_student(integer,text,text,text)")


def test_student_routine_guard_rejects_missing_function_without_writes():
    class Connection:
        def exec_driver_sql(self, query):
            assert query.startswith("SELECT")
            return type("Result", (), {"scalar_one": lambda self: None})()

    with pytest.raises(RuntimeError, match="Libris_Test requires public.create_student"):
        require_student_routine(Connection())


@pytest.fixture
def student_case(test_engine, monkeypatch):
    with test_engine.connect() as connection:
        require_student_routine(connection)

    email = f"student-{uuid4().hex}@gmail.com"
    sender = LocalEmailSender()
    settings = AuthSettings(
        jwt_secret="j" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        allowed_origin=ORIGIN["Origin"], cookie_secure=False, _env_file=None,
    )

    def database_session():
        with Session(test_engine, autoflush=False) as db:
            yield db

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = database_session
    app.dependency_overrides[get_auth_settings] = lambda: settings
    app.dependency_overrides[get_email_sender] = lambda: sender
    monkeypatch.setattr(deps, "get_engine", lambda: test_engine)
    monkeypatch.setattr(auth, "auth_throttle", AuthThrottle())
    try:
        with TestClient(app) as client:
            yield test_engine, client, email, sender
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        with test_engine.begin() as connection:
            account_id = connection.execute(
                select(Account.account_id).where(Account.email == email)
            ).scalar_one_or_none()
            if account_id is not None:
                connection.execute(delete(AuthSession).where(AuthSession.account_id == account_id))
                connection.execute(delete(AuthToken).where(AuthToken.account_id == account_id))
                connection.execute(delete(Student).where(Student.account_id == account_id))
                connection.execute(delete(Account).where(Account.account_id == account_id))


def register(client, default_email, **overrides):
    data = {
        "email": default_email, "first_name": " Ana ", "last_name": " Cruz ",
        "contact_number": "+63 917 123 4567", "password": PASSWORD,
    }
    data.update(overrides)
    return client.post("/auth/register", json=data, headers=ORIGIN)


@pytest.mark.db_integration
def test_student_registration_requires_verification_before_login(student_case):
    engine, client, email, sender = student_case
    registered = register(client, email)
    assert registered.status_code == 202
    assert "token" not in registered.text.lower()
    assert len(sender.messages) == 1
    assert sender.messages[0][:2] == (email, "email_verification")
    raw = sender.messages[0][2]

    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        profile = db.scalar(select(Student).where(Student.account_id == account.account_id))
        token = db.scalar(select(AuthToken).where(AuthToken.account_id == account.account_id))
        assert account.is_active is False and account.email_verified_at is None
        assert verify_password(PASSWORD, account.password_hash)
        assert profile.student_id >= 192021
        assert (profile.first_name, profile.last_name, profile.contact_number) == (
            "Ana", "Cruz", "09171234567"
        )
        assert token.token_hash == token_digest(raw)
        assert raw != token.token_hash
        assert token.token_type == "email_verification"
        assert token.expires_at - token.created_at <= timedelta(hours=24, seconds=5)
        account_id = account.account_id
        student_id = profile.student_id

    denied = client.post("/auth/login", json={"email": email, "password": PASSWORD}, headers=ORIGIN)
    assert denied.status_code == 401
    with Session(engine) as db:
        assert db.scalar(select(AuthSession).where(AuthSession.account_id == account_id)) is None

    verified = client.post("/auth/verify-email", json={"token": raw}, headers=ORIGIN)
    assert verified.status_code == 200
    with Session(engine) as db:
        account = db.get(Account, account_id)
        assert account.is_active and account.email_verified_at is not None
        assert db.scalar(select(AuthToken).where(AuthToken.account_id == account_id)).used_at is not None

    login = client.post("/auth/login", json={"email": email, "password": PASSWORD}, headers=ORIGIN)
    assert login.status_code == 200 and login.json()["next_step"] == "full"
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "Student"
    assert me.json()["profile_id"] == student_id
    assert me.json()["email"] == email

    logged_out = client.post(
        "/auth/logout", headers={**ORIGIN, "X-CSRF-Token": client.cookies.get("lblms_csrf")}
    )
    assert logged_out.status_code == 200
    assert client.get("/auth/me").status_code == 401
    with Session(engine) as db:
        sessions = db.scalars(select(AuthSession).where(AuthSession.account_id == account_id)).all()
        assert len(sessions) == 1 and sessions[0].revoked_at is not None
    assert client.post("/auth/verify-email", json={"token": raw}, headers=ORIGIN).status_code == 400


@pytest.mark.db_integration
def test_resend_invalidates_old_token_without_disclosing_account(student_case):
    engine, client, email, sender = student_case
    assert register(client, email).status_code == 202
    first_token = sender.messages[0][2]
    response = client.post("/auth/resend-verification", json={"email": email}, headers=ORIGIN)
    assert response.status_code == 202
    second_token = sender.messages[1][2]
    assert second_token != first_token
    assert first_token not in response.text and second_token not in response.text
    assert client.post("/auth/verify-email", json={"token": first_token}, headers=ORIGIN).status_code == 400
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        assert account.is_active is False
        assert db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(first_token))) is None
    assert client.post("/auth/verify-email", json={"token": second_token}, headers=ORIGIN).status_code == 200
    unknown = client.post(
        "/auth/resend-verification", json={"email": "unknown-student@gmail.com"}, headers=ORIGIN
    )
    assert unknown.status_code == 202 and unknown.json() == response.json()
    assert len(sender.messages) == 2


@pytest.mark.db_integration
def test_expired_verification_token_does_not_activate_student(student_case):
    engine, client, email, sender = student_case
    assert register(client, email).status_code == 202
    raw = sender.messages[0][2]
    with engine.begin() as connection:
        connection.execute(
            update(AuthToken).where(AuthToken.token_hash == token_digest(raw)).values(
                created_at=datetime.now(timezone.utc) - timedelta(days=2),
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            )
        )
    assert client.post("/auth/verify-email", json={"token": raw}, headers=ORIGIN).status_code == 400
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        assert account.is_active is False and account.email_verified_at is None
        assert db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(raw))).used_at is None


@pytest.mark.db_integration
def test_registration_rejects_invalid_data_and_duplicates(student_case):
    engine, client, email, sender = student_case
    for changes in (
        {"email": "not-gmail@example.com"},
        {"contact_number": "1234"},
        {"password": "short"},
        {"first_name": "  "},
    ):
        assert register(client, email, **changes).status_code == 422
    with Session(engine) as db:
        assert db.scalar(select(Account).where(Account.email == email)) is None
    assert sender.messages == []
    assert sender.messages == []


@pytest.mark.db_integration
def test_duplicate_registration_does_not_create_another_profile_or_token(student_case):
    engine, client, email, sender = student_case
    assert register(client, email).status_code == 202
    assert register(client, email).status_code == 409
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        assert len(db.scalars(select(Student).where(Student.account_id == account.account_id)).all()) == 1
    assert len(sender.messages) == 1
