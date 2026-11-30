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
from app.core.security import hash_password, token_digest, verify_password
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


@pytest.fixture
def verified_student(student_case):
    engine, client, email, sender = student_case
    assert register(client, email).status_code == 202
    raw = sender.messages[-1][2]
    assert client.post("/auth/verify-email", json={"token": raw}, headers=ORIGIN).status_code == 200
    return engine, client, email, sender


def reset_tokens(sender):
    return [raw for _, purpose, raw in sender.messages if purpose == "password_reset"]


@pytest.fixture
def other_student_account(test_engine):
    """A distinct synthetic account to prove reset never touches a peer."""
    now = datetime.now(timezone.utc)
    with Session(test_engine) as db:
        account = Account(
            email=f"reset-peer-{uuid4().hex}@gmail.com",
            password_hash=hash_password("PeerStudentPass123"),
            account_type="Student", is_active=True, email_verified_at=now,
            must_change_password=False, mfa_enabled=False,
        )
        db.add(account)
        db.flush()
        account_id = account.account_id
        db.add(Student(
            account_id=account_id, first_name="Peer", last_name="Student",
            contact_number="09171234568",
        ))
        db.add(AuthSession(
            session_id=uuid4(), account_id=account_id, created_at=now,
            last_activity_at=now, expires_at=now + timedelta(hours=1),
        ))
        db.commit()
    try:
        yield account_id
    finally:
        with test_engine.begin() as connection:
            connection.execute(delete(AuthSession).where(AuthSession.account_id == account_id))
            connection.execute(delete(Student).where(Student.account_id == account_id))
            connection.execute(delete(Account).where(Account.account_id == account_id))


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


@pytest.mark.db_integration
def test_reset_replaces_password_and_revokes_two_student_sessions(verified_student):
    engine, first, email, sender = verified_student
    with TestClient(app) as second:
        assert first.post("/auth/login", json={"email": email, "password": PASSWORD}, headers=ORIGIN).status_code == 200
        assert second.post("/auth/login", json={"email": email, "password": PASSWORD}, headers=ORIGIN).status_code == 200
        with Session(engine) as db:
            account = db.scalar(select(Account).where(Account.email == email))
            account_id = account.account_id
            profile_id = db.scalar(select(Student.student_id).where(Student.account_id == account_id))

        requested = first.post("/auth/forgot-password", json={"email": email}, headers=ORIGIN)
        assert requested.status_code == 202
        raw, = reset_tokens(sender)
        assert raw not in requested.text
        with Session(engine) as db:
            token = db.scalar(select(AuthToken).where(
                AuthToken.account_id == account_id, AuthToken.token_type == "password_reset"
            ))
            assert token.token_hash == token_digest(raw) and token.token_hash != raw
            assert timedelta(minutes=14, seconds=55) <= token.expires_at - token.created_at <= timedelta(minutes=15, seconds=5)

        changed = first.post(
            "/auth/reset-password", json={"token": raw, "new_password": "NewStudentPass123"}, headers=ORIGIN
        )
        assert changed.status_code == 200 and raw not in changed.text
        assert first.get("/auth/me").status_code == 401
        assert second.get("/auth/me").status_code == 401
        with Session(engine) as db:
            account = db.get(Account, account_id)
            assert account.is_active and account.email_verified_at is not None
            assert not verify_password(PASSWORD, account.password_hash)
            assert verify_password("NewStudentPass123", account.password_hash)
            assert db.scalar(select(Student.student_id).where(Student.account_id == account_id)) == profile_id
            assert db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(raw))).used_at is not None
            sessions = db.scalars(select(AuthSession).where(AuthSession.account_id == account_id)).all()
            assert len(sessions) == 2 and all(session.revoked_at is not None for session in sessions)

        assert first.post("/auth/reset-password", json={"token": raw, "new_password": "AnotherPass123"}, headers=ORIGIN).status_code == 400
        assert first.post("/auth/login", json={"email": email, "password": PASSWORD}, headers=ORIGIN).status_code == 401
        assert first.post("/auth/login", json={"email": email, "password": "NewStudentPass123"}, headers=ORIGIN).status_code == 200
        assert first.get("/auth/me").json()["profile_id"] == profile_id


@pytest.mark.db_integration
def test_reset_request_is_generic_for_unknown_and_inactive_student(student_case):
    engine, client, email, sender = student_case
    assert register(client, email).status_code == 202
    unknown = client.post(
        "/auth/forgot-password", json={"email": f"missing-{uuid4().hex}@gmail.com"}, headers=ORIGIN
    )
    inactive = client.post("/auth/forgot-password", json={"email": email}, headers=ORIGIN)
    assert unknown.status_code == inactive.status_code == 202
    assert unknown.json() == inactive.json()
    assert reset_tokens(sender) == []
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        assert account.is_active is False
        assert db.scalar(select(AuthToken).where(
            AuthToken.account_id == account.account_id, AuthToken.token_type == "password_reset"
        )) is None


@pytest.mark.db_integration
def test_reset_reissue_invalidates_old_token_and_wrong_purpose(verified_student):
    engine, client, email, sender = verified_student
    verification_token = sender.messages[0][2]
    wrong_purpose = client.post(
        "/auth/reset-password", json={"token": verification_token, "new_password": "NewStudentPass123"}, headers=ORIGIN
    )
    assert wrong_purpose.status_code == 400
    for _ in range(2):
        assert client.post("/auth/forgot-password", json={"email": email}, headers=ORIGIN).status_code == 202
    first, second = reset_tokens(sender)
    assert first != second
    assert client.post("/auth/reset-password", json={"token": first, "new_password": "NewStudentPass123"}, headers=ORIGIN).status_code == 400
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        assert verify_password(PASSWORD, account.password_hash)
        assert db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(first))) is None
    assert client.post("/auth/reset-password", json={"token": second, "new_password": "NewStudentPass123"}, headers=ORIGIN).status_code == 200


@pytest.mark.db_integration
def test_expired_and_invalid_reset_requests_leave_student_unchanged(verified_student):
    engine, client, email, sender = verified_student
    assert client.post("/auth/forgot-password", json={"email": email}, headers=ORIGIN).status_code == 202
    raw, = reset_tokens(sender)
    assert client.post("/auth/reset-password", json={"token": raw, "new_password": "short"}, headers=ORIGIN).status_code == 422
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        assert verify_password(PASSWORD, account.password_hash)
        assert db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(raw))).used_at is None
    with engine.begin() as connection:
        connection.execute(
            update(AuthToken).where(AuthToken.token_hash == token_digest(raw)).values(
                created_at=datetime.now(timezone.utc) - timedelta(hours=1),
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            )
        )
    assert client.post("/auth/reset-password", json={"token": raw, "new_password": "NewStudentPass123"}, headers=ORIGIN).status_code == 400
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        assert verify_password(PASSWORD, account.password_hash)
        assert db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(raw))).used_at is None


@pytest.mark.db_integration
def test_student_reset_does_not_change_another_account_or_its_session(
    verified_student, other_student_account
):
    engine, client, email, sender = verified_student
    with Session(engine) as db:
        peer = db.get(Account, other_student_account)
        previous_hash = peer.password_hash
        peer_session = db.scalar(select(AuthSession).where(AuthSession.account_id == other_student_account))
        peer_session_id = peer_session.session_id
    assert client.post("/auth/forgot-password", json={"email": email}, headers=ORIGIN).status_code == 202
    raw, = reset_tokens(sender)
    assert client.post(
        "/auth/reset-password", json={"token": raw, "new_password": "NewStudentPass123"}, headers=ORIGIN
    ).status_code == 200
    with Session(engine) as db:
        peer = db.get(Account, other_student_account)
        assert peer.password_hash == previous_hash
        assert peer.is_active and peer.email_verified_at is not None
        assert db.get(AuthSession, peer_session_id).revoked_at is None
