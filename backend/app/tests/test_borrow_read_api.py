"""Offline ownership, access and query validation for Borrowing reads."""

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
    class EmptyDatabase:
        def scalar(self, statement):
            return 0

        def execute(self, statement):
            return SimpleNamespace(mappings=lambda: SimpleNamespace(
                all=lambda: [], one_or_none=lambda: None
            ))

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: EmptyDatabase()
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
    student = role == "Student"
    return Principal(
        account=SimpleNamespace(account_type="Student" if student else "Staff",
                                email_verified_at=object() if student else None,
                                must_change_password=False, mfa_enabled=not student),
        profile=SimpleNamespace(student_id=192021, librarian_id=1209022, role=role),
        role=role, scope=scope, session=SimpleNamespace(),
    )


@pytest.mark.parametrize("path", ["/borrows/mine", "/borrows", "/borrows/123", "/borrows/overdue-summary"])
def test_borrow_reads_require_authentication(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("role", ["Librarian", "Superlibrarian"])
def test_staff_cannot_access_student_mine(client, role):
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role)
    assert client.get("/borrows/mine").status_code == 403


def test_students_cannot_list_staff_borrows(client):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Student")
    assert client.get("/borrows").status_code == 403
    assert client.get("/borrows/overdue-summary").status_code == 403


@pytest.mark.parametrize("role", ["Librarian", "Superlibrarian"])
def test_staff_overdue_summary_is_read_only_and_uses_a_real_count(client, role):
    class Database:
        def scalar(self, statement):
            sql = str(statement)
            assert "borrow.status" in sql
            assert "due_date" in sql and "timezone" in sql
            return 7

        def execute(self, statement):
            sql = str(statement)
            assert "LIMIT" in sql.upper()
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: []))

    app.dependency_overrides[get_db] = lambda: Database()
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role)
    assert client.get("/borrows/overdue-summary").json() == {
        "total": 7, "items": [], "as_of_date": __import__("datetime").datetime.now(
            __import__("zoneinfo").ZoneInfo("Asia/Manila")
        ).date().isoformat(),
    }


@pytest.mark.parametrize("scope", ["mfa_pending", "password_change", "mfa_enroll"])
@pytest.mark.parametrize("path", ["/borrows/mine", "/borrows", "/borrows/123", "/borrows/overdue-summary"])
def test_incomplete_sessions_cannot_read_borrows(client, path, scope):
    role = "Student" if path == "/borrows/mine" else "Librarian"
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role, scope)
    assert client.get(path).status_code == 403


def test_staff_gets_empty_directory(client):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Librarian")
    assert client.get("/borrows").json() == {
        "items": [], "total": 0, "limit": 20, "offset": 0
    }


@pytest.mark.parametrize("query", [
    "status=missing", "limit=0", "limit=101", "offset=-1",
    "q=" + "a" * 101, "student_id=abc", "book_id=abc", "book_id=0",
])
def test_list_rejects_invalid_queries(client, query):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Librarian")
    assert client.get(f"/borrows?{query}").status_code == 422


def test_staff_exact_book_filter_is_applied_to_count_and_rows(client):
    class RecordingDatabase:
        def __init__(self):
            self.statements = []

        def scalar(self, statement):
            self.statements.append(statement)
            return 0

        def execute(self, statement):
            self.statements.append(statement)
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: []))

    database = RecordingDatabase()
    app.dependency_overrides[get_db] = lambda: database
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Librarian")
    assert client.get("/borrows?book_id=12").status_code == 200
    assert len(database.statements) == 2
    for statement in database.statements:
        compiled = statement.compile()
        assert "book_id" in str(compiled)
        assert 12 in compiled.params.values()


@pytest.mark.parametrize("query", ["status=missing", "limit=0", "offset=-1"])
def test_mine_rejects_invalid_queries(client, query):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Student")
    assert client.get(f"/borrows/mine?{query}").status_code == 422


def test_missing_borrow_returns_404_for_staff(client):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Superlibrarian")
    assert client.get("/borrows/2147483647").status_code == 404
