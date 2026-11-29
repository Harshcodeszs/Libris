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
