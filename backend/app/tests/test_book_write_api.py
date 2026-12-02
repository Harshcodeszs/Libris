"""Offline authorization, CSRF and payload boundaries for catalog writes."""

from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.api.deps import Principal, current_principal
from app.core.config import AuthSettings, get_auth_settings
from app.db.session import get_db
from app.main import app


ORIGIN = {"Origin": "http://localhost:5173"}
DETAILS = {"title": " Example ", "author": " Writer ", "category": "Science"}


@pytest.fixture
def client():
    class NoWrites:
        def execute(self, statement):
            raise AssertionError("Invalid or unauthorized request reached the database")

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


def as_role(role, scope="full"):
    staff = role != "Student"
    return Principal(
        account=SimpleNamespace(
            account_type="Staff" if staff else "Student",
            email_verified_at=None if staff else object(),
            must_change_password=False, mfa_enabled=staff,
        ),
        profile=SimpleNamespace(role=role), role=role, scope=scope,
        session=SimpleNamespace(),
    )


@pytest.mark.parametrize(("method", "path"), [
    ("post", "/books"), ("put", "/books/10"), ("delete", "/books/10"),
])
def test_write_requires_authentication(client, method, path):
    payload = {"json": DETAILS} if method != "delete" else {}
    response = getattr(client, method)(path, headers=ORIGIN, **payload)
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path"), [
    ("post", "/books"), ("put", "/books/10"), ("delete", "/books/10"),
])
@pytest.mark.parametrize(("role", "scope"), [
    ("Student", "full"), ("Librarian", "mfa_pending"),
    ("Superlibrarian", "password_change"),
])
def test_students_and_incomplete_staff_cannot_mutate_catalog(client, method, path, role, scope):
    app.dependency_overrides[current_principal] = lambda: as_role(role, scope)
    payload = {"json": DETAILS} if method != "delete" else {}
    response = getattr(client, method)(path, headers=ORIGIN, **payload)
    assert response.status_code == 403


@pytest.mark.parametrize(("method", "path"), [
    ("post", "/books"), ("put", "/books/10"), ("delete", "/books/10"),
])
def test_staff_write_requires_origin_and_csrf(client, method, path):
    app.dependency_overrides[current_principal] = lambda: as_role("Librarian")
    payload = {"json": DETAILS} if method != "delete" else {}
    request = getattr(client, method)
    assert request(path, **payload).status_code == 403
    assert request(path, headers=ORIGIN, **payload).status_code == 403
    client.cookies.set("lblms_csrf", "sample-csrf")
    assert request(path, headers={**ORIGIN, "x-csrf-token": "wrong"}, **payload).status_code == 403


@pytest.mark.parametrize("payload", [
    {"title": " ", "author": "Writer", "category": "Science"},
    {"title": "Book", "author": " ", "category": "Science"},
    {"title": "Book", "author": "Writer", "category": " "},
    {**DETAILS, "status": "Borrowed"},
    {**DETAILS, "status": "Invalid"},
    {**DETAILS, "book_id": 42},
    {**DETAILS, "title": "x" * 256},
])
def test_create_rejects_invalid_data_before_writing(client, payload):
    app.dependency_overrides[current_principal] = lambda: as_role("Superlibrarian")
    client.cookies.set("lblms_csrf", "sample-csrf")
    response = client.post("/books", json=payload,
                           headers={**ORIGIN, "x-csrf-token": "sample-csrf"})
    assert response.status_code == 422


@pytest.mark.parametrize("payload", [
    {**DETAILS, "status": "Invalid"},
    {"title": "New"},
    {**DETAILS, "author": "\t"},
    {**DETAILS, "deleted_at": "2026-01-01"},
])
def test_update_rejects_invalid_data_before_writing(client, payload):
    app.dependency_overrides[current_principal] = lambda: as_role("Librarian")
    client.cookies.set("lblms_csrf", "sample-csrf")
    response = client.put("/books/10", json=payload,
                          headers={**ORIGIN, "x-csrf-token": "sample-csrf"})
    assert response.status_code == 422


def test_create_rolls_back_if_status_routine_fails_after_insert(client):
    class FailingDatabase:
        rolled_back = False

        def scalar(self, statement):
            return 42

        def execute(self, statement):
            raise RuntimeError("status update failed")

        def rollback(self):
            self.rolled_back = True

        def commit(self):
            raise AssertionError("Failed status change must not commit")

    database = FailingDatabase()
    app.dependency_overrides[get_db] = lambda: database
    app.dependency_overrides[current_principal] = lambda: as_role("Librarian")
    client.cookies.set("lblms_csrf", "sample-csrf")
    with pytest.raises(RuntimeError, match="status update failed"):
        client.post("/books", json={**DETAILS, "status": "Damaged"},
                    headers={**ORIGIN, "x-csrf-token": "sample-csrf"})
    assert database.rolled_back is True
