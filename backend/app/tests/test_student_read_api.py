"""Offline Students Read API access and parameter checks."""

from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.api.deps import Principal, current_principal
from app.core.config import AuthSettings, get_auth_settings
from app.db.session import get_db
from app.main import app


@pytest.fixture
def client():
    class EmptyDirectory:
        def scalar(self, statement):
            return 0

        def execute(self, statement):
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: []))

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: EmptyDirectory()
    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(
        jwt_secret="t" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        _env_file=None,
    )
    try:
        with TestClient(app) as instance:
            yield instance
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def sign_in_as(role, scope="full"):
    staff = role != "Student"
    return Principal(
        account=SimpleNamespace(
            account_type="Staff" if staff else "Student",
            email_verified_at=None if staff else object(),
            must_change_password=False, mfa_enabled=staff,
        ),
        profile=SimpleNamespace(student_id=192021, role=role),
        role=role, scope=scope, session=SimpleNamespace(),
    )


@pytest.mark.parametrize("path", ["/students/me", "/students", "/students/192021"])
def test_student_reads_reject_missing_session(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ["/students", "/students/192021"])
def test_student_cannot_read_staff_directory_or_choose_profile_id(client, path):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Student")
    assert client.get(path).status_code == 403


@pytest.mark.parametrize("role", ["Librarian", "Superlibrarian"])
def test_staff_cannot_use_student_self_endpoint(client, role):
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role)
    assert client.get("/students/me").status_code == 403


@pytest.mark.parametrize("role", ["Librarian", "Superlibrarian"])
def test_staff_roles_can_read_student_directory(client, role):
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role)
    assert client.get("/students").json() == {
        "items": [], "total": 0, "limit": 20, "offset": 0
    }


@pytest.mark.parametrize("scope", ["mfa_pending", "mfa_enroll", "password_change"])
def test_incomplete_staff_session_cannot_access_directory(client, scope):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Librarian", scope)
    assert client.get("/students").status_code == 403


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "q=" + "a" * 101])
def test_directory_rejects_invalid_pagination_or_search(client, query):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Librarian")
    assert client.get(f"/students?{query}").status_code == 422
