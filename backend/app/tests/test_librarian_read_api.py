"""Offline Librarians Read API access and parameter checks."""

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
        profile=SimpleNamespace(
            librarian_id=1209021 if role == "Superlibrarian" else 1209022,
            role=role,
        ),
        role=role, scope=scope, session=SimpleNamespace(),
    )


@pytest.mark.parametrize("path", ["/librarians/me", "/librarians", "/librarians/1209022"])
def test_librarian_reads_require_authentication(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ["/librarians/me", "/librarians", "/librarians/1209022"])
def test_student_cannot_read_librarian_profiles(client, path):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Student")
    assert client.get(path).status_code == 403


@pytest.mark.parametrize("path", ["/librarians", "/librarians/1209022", "/librarians/1209021"])
def test_regular_librarian_cannot_use_directory_or_choose_profile_id(client, path):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Librarian")
    assert client.get(path).status_code == 403


@pytest.mark.parametrize("scope", ["mfa_pending", "mfa_enroll", "password_change"])
@pytest.mark.parametrize("path", ["/librarians/me", "/librarians"])
def test_incomplete_staff_sessions_cannot_read_profiles(client, scope, path):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Superlibrarian", scope)
    assert client.get(path).status_code == 403


def test_superlibrarian_can_read_empty_directory(client):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Superlibrarian")
    assert client.get("/librarians").json() == {
        "items": [], "total": 0, "limit": 20, "offset": 0
    }


@pytest.mark.parametrize("query", [
    "limit=0", "limit=101", "offset=-1", "q=" + "a" * 101,
    "role=Student", "is_active=maybe",
])
def test_directory_rejects_invalid_filters_and_pagination(client, query):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Superlibrarian")
    assert client.get(f"/librarians?{query}").status_code == 422
