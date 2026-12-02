"""Offline Fine reads, role boundaries and Manila calendar-day estimates."""

from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.api.deps import Principal, current_principal
from app.api.routes import fines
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
                all=lambda: [], one_or_none=lambda: None,
                one=lambda: {"unpaid": Decimal("0.00"), "paid": Decimal("0.00"),
                             "waived": Decimal("0.00"), "unpaid_count": 0,
                             "paid_count": 0, "waived_count": 0},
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


@pytest.mark.parametrize("path", [
    "/fines/mine", "/fines", "/fines/123", "/fines/mine/overdue-estimates",
    "/fines/overdue-estimates",
])
def test_fine_reads_require_authentication(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ["/fines/mine", "/fines/mine/overdue-estimates"])
@pytest.mark.parametrize("role", ["Librarian", "Superlibrarian"])
def test_staff_cannot_use_student_fine_paths(client, path, role):
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role)
    assert client.get(path).status_code == 403


@pytest.mark.parametrize("path", ["/fines", "/fines/overdue-estimates"])
def test_student_cannot_use_staff_fine_paths(client, path):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Student")
    assert client.get(path).status_code == 403


@pytest.mark.parametrize("path", [
    "/fines/mine", "/fines", "/fines/123", "/fines/mine/overdue-estimates",
    "/fines/overdue-estimates",
])
def test_incomplete_sessions_cannot_read_fines(client, path):
    role = "Student" if "/mine" in path else "Librarian"
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role, "password_change")
    assert client.get(path).status_code == 403


def test_staff_empty_fine_page_has_separate_recorded_totals(client):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Librarian")
    assert client.get("/fines").json() == {
        "items": [], "total": 0, "limit": 20, "offset": 0,
        "recorded_totals": {
            "unpaid": "0.00", "paid": "0.00", "waived": "0.00",
            "unpaid_count": 0, "paid_count": 0, "waived_count": 0,
        },
    }


@pytest.mark.parametrize("path", ["/fines/mine", "/fines"])
@pytest.mark.parametrize("query", [
    "status=overdue", "reason=Other", "limit=0", "limit=101",
    "offset=-1", "q=" + "a" * 101,
])
def test_recorded_lists_reject_invalid_filters(client, path, query):
    role = "Student" if path.endswith("mine") else "Librarian"
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role)
    assert client.get(f"{path}?{query}").status_code == 422


@pytest.mark.parametrize("path", ["/fines/mine/overdue-estimates", "/fines/overdue-estimates"])
def test_estimate_lists_reject_bad_pagination_without_hitting_detail_route(client, path):
    role = "Student" if "/mine/" in path else "Librarian"
    app.dependency_overrides[current_principal] = lambda: sign_in_as(role)
    assert client.get(f"{path}?limit=0").status_code == 422


def test_fine_detail_missing_returns_404(client):
    app.dependency_overrides[current_principal] = lambda: sign_in_as("Superlibrarian")
    assert client.get("/fines/2147483647").status_code == 404


@pytest.mark.parametrize(("due", "now", "days"), [
    ("2026-01-10T15:59:59+00:00", "2026-01-10T15:59:59+00:00", 0),
    ("2026-01-10T15:59:59+00:00", "2026-01-10T16:00:00+00:00", 1),
    ("2026-01-10T16:00:00+00:00", "2026-01-10T16:00:00+00:00", 0),
    ("2026-01-10T15:59:59+00:00", "2026-01-12T16:00:00+00:00", 3),
])
def test_overdue_days_follow_manila_calendar_not_elapsed_hours(due, now, days):
    assert fines._manila_overdue_days(datetime.fromisoformat(due), datetime.fromisoformat(now)) == days
