"""Offline Books Read API authorization and input-boundary checks."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.deps import Principal, current_principal
from app.core.config import AuthSettings, get_auth_settings
from app.db.session import get_db
from app.main import app


@pytest.fixture
def books_client():
    from cryptography.fernet import Fernet

    class EmptyBooksDatabase:
        def scalar(self, statement):
            return 0

        def execute(self, statement):
            return SimpleNamespace(
                mappings=lambda: SimpleNamespace(all=lambda: []),
                one_or_none=lambda: None,
            )

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: EmptyBooksDatabase()
    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(
        jwt_secret="t" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        _env_file=None,
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def as_role(role, scope="full"):
    staff = role in {"Librarian", "Superlibrarian"}
    return Principal(
        account=SimpleNamespace(
            account_type="Staff" if staff else "Student",
            email_verified_at=None if staff else object(),
            must_change_password=False, mfa_enabled=staff,
        ),
        profile=SimpleNamespace(role=role), role=role, scope=scope,
        session=SimpleNamespace(),
    )


@pytest.mark.parametrize("path", ["/books", "/books/42"])
def test_books_require_authentication(books_client, path):
    assert books_client.get(path).status_code == 401


@pytest.mark.parametrize("role", ["Student", "Librarian", "Superlibrarian"])
def test_books_accept_full_sessions_for_all_three_roles(books_client, role):
    app.dependency_overrides[current_principal] = lambda: as_role(role)
    response = books_client.get("/books")
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


@pytest.mark.parametrize("scope", ["password_change", "mfa_enroll", "mfa_pending"])
def test_books_reject_incomplete_staff_authentication(books_client, scope):
    app.dependency_overrides[current_principal] = lambda: as_role("Librarian", scope)
    assert books_client.get("/books").status_code == 403


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
def test_books_reject_invalid_pagination_before_reading_database(books_client, query):
    app.dependency_overrides[current_principal] = lambda: as_role("Student")
    assert books_client.get(f"/books?{query}").status_code == 422
