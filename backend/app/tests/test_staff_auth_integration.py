import os
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import jwt
import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from app.api import deps
from app.api.routes import auth
from app.core.config import AuthSettings, get_auth_settings
from app.core.security import encrypt_mfa, hash_password, verify_password
from app.db.session import get_db
from app.main import app
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.models.librarian import Librarian
from app.services.accounts import AuthThrottle


def validate_test_database_url(raw):
    """Reject unsafe connection targets before constructing a database engine."""
    if not raw:
        raise ValueError("Set LBLMS_TEST_DATABASE_URL for local Libris_Test")
    try:
        url = make_url(raw)
        if (
            url.drivername != "postgresql+psycopg"
            or url.host != "127.0.0.1"
            or url.database != "Libris_Test"
            or not url.username
            or url.query
        ):
            raise ValueError
        return url
    except (ArgumentError, TypeError, ValueError) as exc:
        raise ValueError("Only an explicit local Libris_Test URL is allowed") from None


def verify_test_database(connection):
    """Check actual server identity and installed schema before any write."""
    identity = connection.exec_driver_sql(
        "SELECT current_database(), host(inet_server_addr()), current_schema()"
    ).one()
    if tuple(identity) != ("Libris_Test", "127.0.0.1", "public"):
        raise RuntimeError("Connection is not the local public Libris_Test database")
    tables = set(connection.exec_driver_sql(
        "SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = 'public'"
    ).scalars())
    required = {
        "account", "auth_token", "auth_session", "student",
        "librarian", "book", "borrow", "fine",
    }
    if not required.issubset(tables):
        raise RuntimeError("Libris_Test schema is incomplete")
    columns = set(connection.exec_driver_sql(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = 'auth_session'"
    ).scalars())
    if not {
        "session_id", "account_id", "created_at",
        "last_activity_at", "expires_at", "revoked_at",
    }.issubset(columns):
        raise RuntimeError("Libris_Test auth_session columns are incomplete")


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "postgresql+psycopg://tester@127.0.0.1/Libris",
        "postgresql+psycopg://tester@db.example.com/Libris_Test",
        "postgresql+psycopg://tester@localhost/Libris_Test",
        "postgresql+psycopg://tester@127.0.0.2/Libris_Test",
        "postgresql+psycopg://tester@127.0.0.1/Libris_Test?host=remote",
        "postgresql+psycopg://tester@127.0.0.1/Libris_Test?hostaddr=8.8.8.8",
        "postgresql://tester@127.0.0.1/Libris_Test",
        "sqlite:///Libris_Test",
    ],
)
def test_database_guard_rejects_unsafe_urls_without_connecting(url):
    with pytest.raises(ValueError, match="Libris_Test"):
        validate_test_database_url(url)


def test_database_guard_accepts_only_explicit_local_test_database():
    url = validate_test_database_url(
        "postgresql+psycopg://tester:dummy@127.0.0.1:5432/Libris_Test"
    )
    assert url.host == "127.0.0.1"
    assert url.database == "Libris_Test"
    assert url.drivername == "postgresql+psycopg"


@pytest.mark.parametrize(
    "identity",
    [
        ("Libris", "127.0.0.1", "public"),
        ("Libris_Test", "192.0.2.1", "public"),
        ("Libris_Test", "127.0.0.1", "private"),
    ],
)
def test_connection_guard_rejects_wrong_server_identity_without_writes(identity):
    class Connection:
        def exec_driver_sql(self, query):
            assert query.startswith("SELECT")
            return type("Result", (), {"one": lambda self: identity})()

    with pytest.raises(RuntimeError, match="Libris_Test"):
        verify_test_database(Connection())


@pytest.fixture(scope="module")
def test_engine():
    url = validate_test_database_url(os.environ.get("LBLMS_TEST_DATABASE_URL"))
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            verify_test_database(connection)
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def staff_case(test_engine, monkeypatch):
    """Seed and remove only a synthetic Librarian and their sessions."""
    password = "IntegrationPass123"
    secret = pyotp.random_base32()
    settings = AuthSettings(
        jwt_secret="j" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        allowed_origin="http://localhost:5173", cookie_secure=False, _env_file=None,
    )
    with Session(test_engine) as db:
        account = Account(
            email=f"batch2-{uuid4().hex}@example.test",
            password_hash=hash_password(password), account_type="Staff",
            is_active=True, must_change_password=False, mfa_enabled=True,
            mfa_secret=encrypt_mfa(secret, settings.mfa_encryption_key),
        )
        db.add(account)
        db.flush()
        account_id = account.account_id
        email = account.email
        db.add(Librarian(
            account_id=account_id, first_name="Test", last_name="Librarian", role="Librarian"
        ))
        db.commit()

    def database_session():
        with Session(test_engine, autoflush=False) as db:
            yield db

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = database_session
    app.dependency_overrides[get_auth_settings] = lambda: settings
    monkeypatch.setattr(deps, "get_engine", lambda: test_engine)
    monkeypatch.setattr(auth, "auth_throttle", AuthThrottle())
    try:
        yield test_engine, account_id, email, password, secret, settings
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        with test_engine.begin() as connection:
            connection.execute(delete(AuthSession).where(AuthSession.account_id == account_id))
            connection.execute(delete(Librarian).where(Librarian.account_id == account_id))
            connection.execute(delete(Account).where(Account.account_id == account_id))


@pytest.fixture
def first_signin_case(staff_case):
    engine, account_id, *_ = staff_case
    with Session(engine) as db:
        account = db.get(Account, account_id)
        account.must_change_password = True
        account.mfa_enabled = False
        account.mfa_secret = None
        db.commit()
    return staff_case


def full_login(client, email, password, secret):
    origin = {"Origin": "http://localhost:5173"}
    login = client.post("/auth/login", json={"email": email, "password": password}, headers=origin)
    assert login.status_code == 200
    assert login.json()["next_step"] == "mfa_pending"
    pending = client.cookies.get("lblms_session")
    assert pending
    csrf = client.cookies.get("lblms_csrf")
    assert csrf
    verification = client.post(
        "/auth/mfa/verify", json={"code": pyotp.TOTP(secret).now()},
        headers={**origin, "X-CSRF-Token": csrf},
    )
    assert verification.status_code == 200
    assert verification.json()["next_step"] == "full"
    full = client.cookies.get("lblms_session")
    assert full and full != pending
    return pending, full


def session_id(token, settings):
    return UUID(jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])["jti"])


@pytest.mark.db_integration
def test_mfa_replaces_restricted_session_and_rejects_old_cookie(staff_case):
    engine, account_id, email, password, secret, settings = staff_case
    with TestClient(app) as client:
        pending, full = full_login(client, email, password, secret)
        assert client.get("/auth/me").status_code == 200
        with Session(engine) as db:
            assert db.get(AuthSession, session_id(pending, settings)).revoked_at is not None
            assert db.get(AuthSession, session_id(full, settings)).revoked_at is None
        with TestClient(app) as stale:
            stale.cookies.set("lblms_session", pending, domain="testserver.local", path="/")
            assert stale.get("/auth/me").status_code == 401


@pytest.mark.db_integration
def test_logout_revokes_only_one_of_two_full_sessions(staff_case):
    engine, account_id, email, password, secret, settings = staff_case
    with TestClient(app) as first, TestClient(app) as second:
        _, first_token = full_login(first, email, password, secret)
        _, second_token = full_login(second, email, password, secret)
        assert first.get("/auth/me").status_code == 200
        assert second.get("/auth/me").status_code == 200
        logout = second.post(
            "/auth/logout",
            headers={"Origin": "http://localhost:5173", "X-CSRF-Token": second.cookies.get("lblms_csrf")},
        )
        assert logout.status_code == 200
        assert first.get("/auth/me").status_code == 200
        with Session(engine) as db:
            assert db.get(AuthSession, session_id(first_token, settings)).revoked_at is None
            assert db.get(AuthSession, session_id(second_token, settings)).revoked_at is not None
        with TestClient(app) as stale:
            stale.cookies.set("lblms_session", second_token, domain="testserver.local", path="/")
            assert stale.get("/auth/me").status_code == 401


@pytest.mark.db_integration
def test_revoked_full_session_cannot_be_reused(staff_case):
    engine, account_id, email, password, secret, settings = staff_case
    with TestClient(app) as client:
        _, token = full_login(client, email, password, secret)
        assert client.get("/auth/me").status_code == 200
        with engine.begin() as connection:
            result = connection.execute(
                update(AuthSession)
                .where(AuthSession.account_id == account_id, AuthSession.session_id == session_id(token, settings))
                .values(revoked_at=datetime.now(timezone.utc))
            )
            assert result.rowcount == 1
        assert client.get("/auth/me").status_code == 401


@pytest.mark.db_integration
def test_staff_idle_timeout_is_enforced_by_postgres(staff_case):
    engine, account_id, email, password, secret, settings = staff_case
    with TestClient(app) as client:
        _, token = full_login(client, email, password, secret)
        assert client.get("/auth/me").status_code == 200
        with engine.begin() as connection:
            result = connection.execute(
                update(AuthSession)
                .where(AuthSession.account_id == account_id, AuthSession.session_id == session_id(token, settings))
                .values(last_activity_at=datetime.now(timezone.utc) - timedelta(minutes=31))
            )
            assert result.rowcount == 1
        assert client.get("/auth/me").status_code == 401
        with Session(engine) as db:
            assert db.get(AuthSession, session_id(token, settings)).last_activity_at < (
                datetime.now(timezone.utc) - timedelta(minutes=30)
            )


@pytest.mark.db_integration
def test_absolute_expiration_rejects_active_full_session(staff_case):
    engine, account_id, email, password, secret, settings = staff_case
    with TestClient(app) as client:
        _, token = full_login(client, email, password, secret)
        assert client.get("/auth/me").status_code == 200
        now = datetime.now(timezone.utc)
        with engine.begin() as connection:
            result = connection.execute(
                update(AuthSession)
                .where(AuthSession.account_id == account_id, AuthSession.session_id == session_id(token, settings))
                .values(created_at=now - timedelta(hours=9), expires_at=now - timedelta(minutes=1))
            )
            assert result.rowcount == 1
        assert client.get("/auth/me").status_code == 401


@pytest.mark.db_integration
def test_first_signin_requires_password_change_and_mfa_enrollment(first_signin_case):
    engine, account_id, email, password, _, settings = first_signin_case
    origin = {"Origin": "http://localhost:5173"}
    with TestClient(app) as client:
        login = client.post("/auth/login", json={"email": email, "password": password}, headers=origin)
        assert login.status_code == 200
        assert login.json()["next_step"] == "password_change"
        password_session = client.cookies.get("lblms_session")
        assert client.get("/auth/me").status_code == 403

        changed = client.post(
            "/auth/change-password",
            json={"current_password": password, "new_password": "NewIntegrationPass123"},
            headers={**origin, "X-CSRF-Token": client.cookies.get("lblms_csrf")},
        )
        assert changed.status_code == 200
        assert changed.json()["next_step"] == "mfa_enroll"
        enroll_session = client.cookies.get("lblms_session")
        assert enroll_session != password_session
        assert client.get("/auth/me").status_code == 403
        with Session(engine) as db:
            assert db.get(AuthSession, session_id(password_session, settings)).revoked_at is not None
            account = db.get(Account, account_id)
            assert not account.must_change_password
            assert not account.mfa_enabled
            assert verify_password("NewIntegrationPass123", account.password_hash)
            assert not verify_password(password, account.password_hash)
        with TestClient(app) as stale:
            stale.cookies.set("lblms_session", password_session, domain="testserver.local", path="/")
            assert stale.get("/auth/me").status_code == 401

        enrolled = client.post(
            "/auth/mfa/enroll",
            headers={**origin, "X-CSRF-Token": client.cookies.get("lblms_csrf")},
        )
        assert enrolled.status_code == 200
        uri = enrolled.json()["otpauth_uri"]
        assert urlparse(uri).scheme == "otpauth"
        secret = parse_qs(urlparse(uri).query)["secret"][0]
        with Session(engine) as db:
            account = db.get(Account, account_id)
            assert account.mfa_secret and secret not in account.mfa_secret
            assert not account.mfa_enabled

        confirmed = client.post(
            "/auth/mfa/confirm", json={"code": pyotp.TOTP(secret).now()},
            headers={**origin, "X-CSRF-Token": client.cookies.get("lblms_csrf")},
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["next_step"] == "full"
        me = client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["role"] == "Librarian"
        assert me.json()["must_change_password"] is False
        with Session(engine) as db:
            assert db.get(Account, account_id).mfa_enabled
            assert db.get(AuthSession, session_id(enroll_session, settings)).revoked_at is not None
        with TestClient(app) as stale:
            stale.cookies.set("lblms_session", enroll_session, domain="testserver.local", path="/")
            assert stale.get("/auth/me").status_code == 401


@pytest.mark.db_integration
def test_password_change_revokes_all_prior_sessions(staff_case):
    engine, account_id, email, password, secret, settings = staff_case
    origin = {"Origin": "http://localhost:5173"}
    with TestClient(app) as first, TestClient(app) as second:
        _, first_token = full_login(first, email, password, secret)
        _, second_token = full_login(second, email, password, secret)
        changed = first.post(
            "/auth/change-password",
            json={"current_password": password, "new_password": "NewIntegrationPass123"},
            headers={**origin, "X-CSRF-Token": first.cookies.get("lblms_csrf")},
        )
        assert changed.status_code == 200
        assert changed.json()["next_step"] == "mfa_pending"
        pending = first.cookies.get("lblms_session")
        assert pending not in (first_token, second_token)
        with Session(engine) as db:
            assert db.get(AuthSession, session_id(first_token, settings)).revoked_at is not None
            assert db.get(AuthSession, session_id(second_token, settings)).revoked_at is not None
            assert db.get(AuthSession, session_id(pending, settings)).revoked_at is None
            assert verify_password("NewIntegrationPass123", db.get(Account, account_id).password_hash)
        assert second.get("/auth/me").status_code == 401
        assert first.get("/auth/me").status_code == 403
        with TestClient(app) as stale:
            stale.cookies.set("lblms_session", first_token, domain="testserver.local", path="/")
            assert stale.get("/auth/me").status_code == 401
        verified = first.post(
            "/auth/mfa/verify", json={"code": pyotp.TOTP(secret).now()},
            headers={**origin, "X-CSRF-Token": first.cookies.get("lblms_csrf")},
        )
        assert verified.status_code == 200
        assert verified.json()["next_step"] == "full"
        assert first.get("/auth/me").status_code == 200
        with Session(engine) as db:
            assert db.get(AuthSession, session_id(pending, settings)).revoked_at is not None
