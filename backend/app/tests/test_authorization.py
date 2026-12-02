import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


def test_restricted_session_cannot_use_normal_protected_dependency():
    from app.api.deps import authorize

    with pytest.raises(HTTPException) as error:
        authorize("mfa_pending", "Staff", "Librarian", {"Librarian"})
    assert error.value.status_code == 403


def test_unverified_student_and_wrong_staff_role_are_rejected():
    from app.api.deps import authorize

    with pytest.raises(HTTPException) as error:
        authorize("full", "Student", "Student", {"Librarian"}, email_verified=False)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        authorize("full", "Staff", "Librarian", {"Superlibrarian"})
    assert error.value.status_code == 403


def test_full_access_rejected_when_staff_has_not_completed_mfa():
    from app.api.deps import authorize

    with pytest.raises(HTTPException) as error:
        authorize("full", "Staff", "Librarian", {"Librarian"}, mfa_verified=False)
    assert error.value.status_code == 403


def test_restricted_staff_session_cannot_access_me_even_with_valid_cookie():
    from types import SimpleNamespace
    from app.api.deps import Principal, current_principal
    from app.core.config import AuthSettings, get_auth_settings
    from cryptography.fernet import Fernet
    from app.main import app

    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(
        jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode()
    )
    app.dependency_overrides[current_principal] = lambda: Principal(
        account=SimpleNamespace(account_id=3, account_type="Staff", is_active=True,
                                must_change_password=False, mfa_enabled=False, email_verified_at=None),
        profile=SimpleNamespace(librarian_id=1209021, role="Superlibrarian"),
        role="Superlibrarian", scope="mfa_enroll", session=SimpleNamespace(),
    )
    try:
        response = TestClient(app).get("/auth/me")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403


def test_revoked_or_expired_session_cannot_authenticate():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from uuid import UUID, uuid4
    from cryptography.fernet import Fernet
    from app.api.deps import current_principal
    from app.core.config import AuthSettings
    from app.core.security import issue_jwt
    from starlette.requests import Request

    settings = AuthSettings(jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode())
    identifier = uuid4()
    token = issue_jwt(17, "full", settings.jwt_secret, timedelta(minutes=5), str(identifier))
    request = Request({"type": "http", "method": "GET", "path": "/auth/me",
                       "headers": [(b"cookie", f"lblms_session={token}".encode())]})

    class Database:
        def __init__(self, session):
            self.session = session

        def get(self, model, key):
            assert isinstance(key, UUID)
            return self.session

    for revoked_at, expiry in (
        (datetime.now(timezone.utc), datetime.now(timezone.utc) + timedelta(minutes=5)),
        (None, datetime.now(timezone.utc) - timedelta(minutes=1)),
    ):
        session = SimpleNamespace(session_id=identifier, account_id=17, revoked_at=revoked_at,
                                  expires_at=expiry)
        with pytest.raises(HTTPException) as error:
            current_principal(request, Database(session), settings)
        assert error.value.status_code == 401


@pytest.mark.parametrize(
    ("account_type", "elapsed_minutes", "expected_allowed"),
    [
        ("Staff", 29, True),
        ("Staff", 29.999, True),
        ("Staff", 30, False),
        ("Student", 59, True),
        ("Student", 59.999, True),
        ("Student", 60, False),
    ],
)
def test_idle_activity_is_accepted_only_before_role_specific_boundary(
    account_type, elapsed_minutes, expected_allowed
):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from uuid import uuid4
    from sqlalchemy.dialects import postgresql
    from app.services.sessions import touch_full_session

    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    session = SimpleNamespace(
        session_id=uuid4(), account_id=17, last_activity_at=now - timedelta(minutes=elapsed_minutes),
        expires_at=now + timedelta(hours=2), revoked_at=None,
    )

    class Connection:
        def execute(self, statement):
            compiled = statement.compile(dialect=postgresql.dialect())
            sql = str(compiled)
            assert "revoked_at IS NULL" in sql
            assert "expires_at >" in sql
            assert "last_activity_at >" in sql
            assert "account_id =" in sql
            assert "RETURNING" in sql
            assert compiled.params["session_id_1"] == session.session_id
            assert compiled.params["account_id_1"] == session.account_id
            assert compiled.params["expires_at_1"] == now
            assert compiled.params["last_activity_at"] == now
            self.cutoff = compiled.params["last_activity_at_1"]
            return SimpleNamespace(scalar_one_or_none=lambda: (
                session.session_id if session.revoked_at is None
                and session.expires_at > now and session.last_activity_at > self.cutoff
                else None
            ))

    class Engine:
        def begin(self):
            from contextlib import nullcontext
            return nullcontext(self.connection)

        def __init__(self):
            self.connection = Connection()

    engine = Engine()
    assert touch_full_session(engine, session.session_id, session.account_id, account_type, now=now) is expected_allowed
    assert engine.connection.cutoff == now - timedelta(minutes=30 if account_type == "Staff" else 60)


def test_idle_touch_cannot_revive_revoked_or_absolutely_expired_session():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from uuid import uuid4
    from contextlib import nullcontext
    from sqlalchemy.dialects import postgresql
    from app.services.sessions import touch_full_session

    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    identifier = uuid4()

    class Connection:
        def __init__(self, revoked_at, expires_at):
            self.revoked_at = revoked_at
            self.expires_at = expires_at

        def execute(self, statement):
            compiled = statement.compile(dialect=postgresql.dialect())
            sql = str(compiled)
            assert "revoked_at IS NULL" in sql and "expires_at >" in sql
            return SimpleNamespace(scalar_one_or_none=lambda: (
                identifier if self.revoked_at is None
                and self.expires_at > compiled.params["expires_at_1"] else None
            ))

    class Engine:
        def __init__(self, revoked_at, expires_at):
            self.connection = Connection(revoked_at, expires_at)

        def begin(self):
            return nullcontext(self.connection)

    assert not touch_full_session(
        Engine(now, now + timedelta(hours=8)), identifier, 17, "Staff", now=now
    )
    assert not touch_full_session(
        Engine(None, now), identifier, 17, "Student", now=now
    )


def test_idle_touch_uses_database_clock_across_workers():
    from contextlib import nullcontext
    from datetime import timedelta
    from types import SimpleNamespace
    from uuid import uuid4
    from sqlalchemy.dialects import postgresql
    from app.services.sessions import touch_full_session

    class Connection:
        def execute(self, statement):
            compiled = statement.compile(dialect=postgresql.dialect())
            sql = str(compiled)
            assert sql.count("statement_timestamp()") >= 3
            assert timedelta(minutes=30) in compiled.params.values()
            return SimpleNamespace(scalar_one_or_none=lambda: uuid4())

    class Engine:
        def begin(self):
            return nullcontext(Connection())

    assert touch_full_session(Engine(), uuid4(), 17, "Staff")


@pytest.mark.parametrize(
    ("account_type", "touch_allowed"),
    [("Staff", False), ("Staff", True), ("Student", False), ("Student", True)],
)
def test_full_cookie_requires_successful_idle_touch_without_committing_endpoint_work(
    monkeypatch, account_type, touch_allowed
):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from uuid import uuid4
    from cryptography.fernet import Fernet
    from starlette.requests import Request
    from app.api import deps
    from app.core.config import AuthSettings
    from app.core.security import issue_jwt
    from app.models.account import Account
    from app.models.auth_session import AuthSession

    settings = AuthSettings(jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode())
    session_id = uuid4()
    token = issue_jwt(17, "full", settings.jwt_secret, timedelta(hours=8), str(session_id))
    request = Request({"type": "http", "method": "GET", "path": "/auth/me",
                       "headers": [(b"cookie", f"lblms_session={token}".encode())]})
    account = SimpleNamespace(account_id=17, account_type=account_type, is_active=True,
                              email_verified_at=datetime.now(timezone.utc), must_change_password=False,
                              mfa_enabled=True)
    session = SimpleNamespace(session_id=session_id, account_id=17, revoked_at=None,
                              expires_at=datetime.now(timezone.utc) + timedelta(hours=8))

    class Database:
        def get(self, model, key):
            return session if model is AuthSession else account if model is Account else None

        def scalar(self, statement):
            return SimpleNamespace(role="Librarian", deleted_at=None) if account_type == "Staff" else SimpleNamespace(student_id=192021)

        def commit(self):
            raise AssertionError("Authentication must not commit endpoint database work")

    engine = object()
    monkeypatch.setattr(deps, "get_engine", lambda: engine, raising=False)
    calls = []
    monkeypatch.setattr(
        deps, "touch_full_session",
        lambda passed_engine, sid, aid, role: calls.append((passed_engine, sid, aid, role)) or touch_allowed,
        raising=False,
    )
    if touch_allowed:
        assert deps.current_principal(request, Database(), settings).scope == "full"
    else:
        with pytest.raises(HTTPException) as error:
            deps.current_principal(request, Database(), settings)
        assert error.value.status_code == 401
    assert calls == [(engine, session_id, 17, account_type)]


def test_restricted_cookie_does_not_use_idle_timeout(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from uuid import uuid4
    from cryptography.fernet import Fernet
    from starlette.requests import Request
    from app.api import deps
    from app.core.config import AuthSettings
    from app.core.security import issue_jwt
    from app.models.account import Account
    from app.models.auth_session import AuthSession

    settings = AuthSettings(jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode())
    session_id = uuid4()
    token = issue_jwt(17, "mfa_pending", settings.jwt_secret, timedelta(minutes=5), str(session_id))
    request = Request({"type": "http", "method": "GET", "path": "/auth/me",
                       "headers": [(b"cookie", f"lblms_session={token}".encode())]})
    account = SimpleNamespace(account_id=17, account_type="Staff", is_active=True)
    session = SimpleNamespace(session_id=session_id, account_id=17, revoked_at=None,
                              expires_at=datetime.now(timezone.utc) + timedelta(minutes=5))

    class Database:
        def get(self, model, key):
            return session if model is AuthSession else account if model is Account else None

        def scalar(self, statement):
            return SimpleNamespace(role="Librarian", deleted_at=None)

    monkeypatch.setattr(
        deps, "touch_full_session", lambda *args: (_ for _ in ()).throw(
            AssertionError("Restricted sessions must use only their absolute deadline")
        ), raising=False,
    )
    assert deps.current_principal(request, Database(), settings).scope == "mfa_pending"


def test_password_change_and_reset_still_revoke_all_account_sessions():
    from datetime import datetime, timezone
    from sqlalchemy.dialects import postgresql
    from app.services.sessions import revoke_sessions

    class Database:
        def execute(self, statement):
            compiled = statement.compile(dialect=postgresql.dialect())
            sql = str(compiled)
            assert "account_id =" in sql
            assert "revoked_at IS NULL" in sql
            assert "session_id =" not in sql
            assert compiled.params["account_id_1"] == 17
            assert isinstance(compiled.params["revoked_at"], datetime)
            assert compiled.params["revoked_at"].tzinfo == timezone.utc

    revoke_sessions(Database(), 17)
