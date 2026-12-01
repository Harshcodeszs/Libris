"""Offline write-route authorization and payload checks for Librarian management."""

from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.api.deps import Principal, current_principal
from app.core.config import AuthSettings, get_auth_settings
from app.db.session import get_db
from app.main import app


ORIGIN = {"Origin": "http://localhost:5173"}
PROFILE = {
    "first_name": "Ada", "last_name": "Lovelace",
    "email": "ada@example.test",
}
CREATE = {**PROFILE, "temporary_password": "TemporaryPass123"}


@pytest.fixture
def client():
    class NoDatabase:
        def execute(self, statement):
            raise AssertionError("Unauthorized/invalid request must not write")

        def rollback(self):
            pass

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: NoDatabase()
    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(
        jwt_secret="t" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        allowed_origin=ORIGIN["Origin"], _env_file=None,
    )
    try:
        with TestClient(app) as instance:
            yield instance
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def role(name, scope="full", mfa=True):
    staff = name != "Student"
    return Principal(
        account=SimpleNamespace(account_type="Staff" if staff else "Student",
                                email_verified_at=None if staff else object(),
                                must_change_password=False, mfa_enabled=mfa),
        profile=SimpleNamespace(librarian_id=1209021 if name == "Superlibrarian" else 1209022,
                                role=name),
        role=name, scope=scope, session=SimpleNamespace(),
    )


@pytest.mark.parametrize(("method", "path"), [
    ("post", "/librarians"), ("put", "/librarians/1209022"),
    ("delete", "/librarians/1209022"),
])
def test_write_requires_authentication(client, method, path):
    payload = {"json": CREATE if method == "post" else PROFILE} if method != "delete" else {}
    assert getattr(client, method)(path, headers=ORIGIN, **payload).status_code == 401


@pytest.mark.parametrize(("method", "path"), [
    ("post", "/librarians"), ("put", "/librarians/1209022"),
    ("delete", "/librarians/1209022"),
])
@pytest.mark.parametrize(("name", "scope", "mfa"), [
    ("Student", "full", False), ("Librarian", "full", True),
    ("Superlibrarian", "password_change", False),
    ("Superlibrarian", "mfa_enroll", False),
    ("Superlibrarian", "mfa_pending", True),
    ("Superlibrarian", "full", False),
])
def test_write_rejects_non_super_or_incomplete_mfa(client, method, path, name, scope, mfa):
    app.dependency_overrides[current_principal] = lambda: role(name, scope, mfa)
    payload = {"json": CREATE if method == "post" else PROFILE} if method != "delete" else {}
    assert getattr(client, method)(path, headers=ORIGIN, **payload).status_code == 403


@pytest.mark.parametrize(("method", "path"), [
    ("post", "/librarians"), ("put", "/librarians/1209022"),
    ("delete", "/librarians/1209022"),
])
def test_write_requires_origin_and_csrf(client, method, path):
    app.dependency_overrides[current_principal] = lambda: role("Superlibrarian")
    payload = {"json": CREATE if method == "post" else PROFILE} if method != "delete" else {}
    call = getattr(client, method)
    assert call(path, **payload).status_code == 403
    assert call(path, headers=ORIGIN, **payload).status_code == 403
    client.cookies.set("lblms_csrf", "csrf")
    assert call(path, headers={**ORIGIN, "x-csrf-token": "wrong"}, **payload).status_code == 403


@pytest.mark.parametrize("payload", [
    {**CREATE, "role": "Superlibrarian"},
    {**CREATE, "account_id": 12},
    {**CREATE, "first_name": "   "},
    {**CREATE, "email": "not-email"},
    {**CREATE, "temporary_password": "weak"},
    {**CREATE, "email": "x" * 245 + "@example.com"},
])
def test_create_rejects_invalid_or_privileged_fields(client, payload):
    app.dependency_overrides[current_principal] = lambda: role("Superlibrarian")
    client.cookies.set("lblms_csrf", "csrf")
    assert client.post("/librarians", json=payload, headers={
        **ORIGIN, "x-csrf-token": "csrf",
    }).status_code == 422


@pytest.mark.parametrize("payload", [
    {**PROFILE, "role": "Superlibrarian"},
    {**PROFILE, "is_active": False},
    {**PROFILE, "first_name": " \t "},
    {**PROFILE, "temporary_password": "weak"},
    {"email": "ada@example.test"},
])
def test_update_rejects_invalid_or_privileged_fields(client, payload):
    app.dependency_overrides[current_principal] = lambda: role("Superlibrarian")
    client.cookies.set("lblms_csrf", "csrf")
    assert client.put("/librarians/1209022", json=payload, headers={
        **ORIGIN, "x-csrf-token": "csrf",
    }).status_code == 422


@pytest.mark.parametrize("method", ["put", "delete"])
def test_reserved_superlibrarian_cannot_be_changed_by_write_routes(client, method):
    app.dependency_overrides[current_principal] = lambda: role("Superlibrarian")
    client.cookies.set("lblms_csrf", "csrf")
    kwargs = {"json": PROFILE} if method == "put" else {}
    assert getattr(client, method)("/librarians/1209021", headers={
        **ORIGIN, "x-csrf-token": "csrf",
    }, **kwargs).status_code == 403


@pytest.mark.parametrize(("method", "path", "payload"), [
    ("post", "/librarians", {**CREATE, "temporary_password": "SecretWithoutDigit"}),
    ("put", "/librarians/1209022", {**PROFILE, "temporary_password": "SecretWithoutDigit"}),
])
def test_invalid_temporary_password_is_never_echoed_in_response(client, method, path, payload):
    app.dependency_overrides[current_principal] = lambda: role("Superlibrarian")
    client.cookies.set("lblms_csrf", "csrf")
    response = getattr(client, method)(
        path, json=payload, headers={**ORIGIN, "x-csrf-token": "csrf"},
    )
    assert response.status_code == 422
    assert "SecretWithoutDigit" not in response.text
