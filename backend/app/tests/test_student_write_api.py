"""Offline Student self-profile write authorization and input checks."""

from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.api.deps import Principal, current_principal
from app.core.config import AuthSettings, get_auth_settings
from app.db.session import get_db
from app.main import app


ORIGIN = {"Origin": "http://localhost:5173"}
PROFILE = {"first_name": "Ana", "last_name": "Cruz", "contact_number": "09171234567"}


@pytest.fixture
def client():
    class NoWrites:
        def execute(self, statement):
            raise AssertionError("Rejected request reached the database")

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: NoWrites()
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


def principal(role="Student", scope="full", verified=True):
    student = role == "Student"
    return Principal(
        account=SimpleNamespace(
            account_id=1001, account_type="Student" if student else "Staff",
            email_verified_at=object() if student and verified else None,
            must_change_password=False, mfa_enabled=not student,
        ),
        profile=SimpleNamespace(student_id=192021, account_id=1001, role=role),
        role=role, scope=scope, session=SimpleNamespace(),
    )


def headers():
    return {**ORIGIN, "x-csrf-token": "test-csrf"}


def test_update_requires_login(client):
    assert client.put("/students/me", json=PROFILE, headers=ORIGIN).status_code == 401


@pytest.mark.parametrize(("role", "scope", "verified"), [
    ("Librarian", "full", False), ("Superlibrarian", "full", False),
    ("Student", "password_change", True), ("Student", "full", False),
])
def test_only_verified_student_with_full_session_can_update(client, role, scope, verified):
    app.dependency_overrides[current_principal] = lambda: principal(role, scope, verified)
    assert client.put("/students/me", json=PROFILE, headers=ORIGIN).status_code == 403


def test_update_requires_origin_and_csrf(client):
    app.dependency_overrides[current_principal] = principal
    assert client.put("/students/me", json=PROFILE).status_code == 403
    assert client.put("/students/me", json=PROFILE, headers=ORIGIN).status_code == 403
    client.cookies.set("lblms_csrf", "test-csrf")
    assert client.put("/students/me", json=PROFILE, headers={
        **ORIGIN, "x-csrf-token": "wrong",
    }).status_code == 403


@pytest.mark.parametrize("path", ["/students/192021", "/students/192022"])
def test_student_cannot_choose_profile_in_path(client, path):
    app.dependency_overrides[current_principal] = principal
    client.cookies.set("lblms_csrf", "test-csrf")
    assert client.put(path, json=PROFILE, headers=headers()).status_code == 405


@pytest.mark.parametrize("payload", [
    {**PROFILE, "student_id": 192022},
    {**PROFILE, "account_id": 2002},
    {**PROFILE, "email": "new@example.test"},
    {**PROFILE, "max_loan": 100},
    {**PROFILE, "password": "Password123"},
    {**PROFILE, "is_active": False},
    {**PROFILE, "first_name": " "},
    {**PROFILE, "last_name": "\t"},
    {**PROFILE, "contact_number": ""},
    {**PROFILE, "contact_number": None},
    {**PROFILE, "contact_number": "08171234567"},
    {**PROFILE, "contact_number": "0917123456"},
    {**PROFILE, "contact_number": "091712345678"},
    {**PROFILE, "contact_number": "9171234567"},
    {**PROFILE, "contact_number": "not-a-phone"},
    {"first_name": "Ana", "last_name": "Cruz"},
    {"first_name": "Ana", "contact_number": "09171234567"},
])
def test_rejects_invalid_or_protected_profile_fields(client, payload):
    app.dependency_overrides[current_principal] = principal
    client.cookies.set("lblms_csrf", "test-csrf")
    assert client.put("/students/me", json=payload, headers=headers()).status_code == 422
