"""Offline authorization and payload boundaries for Borrowing writes."""

from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.api.deps import Principal, current_principal
from app.core.config import AuthSettings, get_auth_settings
from app.db.session import get_db
from app.main import app


ORIGIN = {"Origin": "http://localhost:5173"}
OPERATIONS = [
    ("post", "/borrows/requests", {"book_id": 1}, "Student"),
    ("post", "/borrows/1/cancel", None, "Student"),
    ("post", "/borrows/1/approve", None, "Librarian"),
    ("post", "/borrows/1/reject", {"reason": "Not available"}, "Librarian"),
    ("post", "/borrows/desk", {"student_id": 192021, "book_id": 1}, "Librarian"),
    ("post", "/borrows/1/return", None, "Librarian"),
]


@pytest.fixture
def client():
    class NoWrites:
        def scalar(self, statement):
            raise AssertionError("Rejected request reached database")

        def execute(self, statement):
            raise AssertionError("Rejected request reached database")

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


def principal(role, *, scope="full", verified=True, mfa=True):
    student = role == "Student"
    return Principal(
        account=SimpleNamespace(
            account_id=1, account_type="Student" if student else "Staff",
            email_verified_at=object() if student and verified else None,
            must_change_password=False, mfa_enabled=mfa,
        ),
        profile=SimpleNamespace(
            student_id=192021 if student else None,
            librarian_id=1209022 if not student else None,
            role=role,
        ),
        role=role, scope=scope, session=SimpleNamespace(),
    )


@pytest.mark.parametrize(("method", "path", "payload", "role"), OPERATIONS)
def test_unauthenticated_write_is_rejected(client, method, path, payload, role):
    assert client.post(path, json=payload, headers=ORIGIN).status_code == 401


@pytest.mark.parametrize(("method", "path", "payload", "role"), OPERATIONS)
def test_other_role_cannot_write(client, method, path, payload, role):
    other = "Librarian" if role == "Student" else "Student"
    app.dependency_overrides[current_principal] = lambda: principal(other)
    assert client.post(path, json=payload, headers=ORIGIN).status_code == 403


@pytest.mark.parametrize(("method", "path", "payload", "role"), OPERATIONS)
def test_incomplete_session_cannot_write(client, method, path, payload, role):
    app.dependency_overrides[current_principal] = lambda: principal(role, scope="mfa_pending")
    assert client.post(path, json=payload, headers=ORIGIN).status_code == 403


@pytest.mark.parametrize(("method", "path", "payload", "role"), OPERATIONS)
def test_origin_and_csrf_are_required(client, method, path, payload, role):
    app.dependency_overrides[current_principal] = lambda: principal(role)
    assert client.post(path, json=payload).status_code == 403
    assert client.post(path, json=payload, headers=ORIGIN).status_code == 403
    client.cookies.set("lblms_csrf", "expected")
    assert client.post(path, json=payload, headers={
        **ORIGIN, "x-csrf-token": "wrong",
    }).status_code == 403


@pytest.mark.parametrize(("path", "payload", "role"), [
    ("/borrows/requests", {"book_id": 1, "student_id": 192022}, "Student"),
    ("/borrows/requests", {"book_id": 1, "due_date": "2030-01-01"}, "Student"),
    ("/borrows/requests", {"book_id": 0}, "Student"),
    ("/borrows/requests", {}, "Student"),
    ("/borrows/desk", {"student_id": 192021, "book_id": 1,
                       "due_date": "2030-01-01"}, "Librarian"),
    ("/borrows/desk", {"student_id": 192021, "book_id": 1,
                       "processed_by_id": 1209021}, "Librarian"),
    ("/borrows/desk", {"student_id": 0, "book_id": 1}, "Librarian"),
    ("/borrows/1/reject", {"reason": " "}, "Librarian"),
    ("/borrows/1/reject", {"reason": "x" * 501}, "Librarian"),
    ("/borrows/1/approve", {"due_date": "2030-01-01"}, "Librarian"),
    ("/borrows/1/return", {"fine_amount": "1"}, "Librarian"),
])
def test_protected_or_invalid_payload_is_rejected(client, path, payload, role):
    app.dependency_overrides[current_principal] = lambda: principal(role)
    client.cookies.set("lblms_csrf", "expected")
    assert client.post(path, json=payload, headers={
        **ORIGIN, "x-csrf-token": "expected",
    }).status_code == 422


def test_manila_due_date_preserves_local_issue_time():
    from app.services.borrows import due_date

    issued = datetime(2026, 12, 2, 23, 30, tzinfo=ZoneInfo("Asia/Manila"))
    assert due_date(issued) == datetime(2026, 12, 16, 23, 30,
                                        tzinfo=ZoneInfo("Asia/Manila"))


@pytest.mark.parametrize(("returned", "days"), [
    (datetime(2026, 12, 16, 15, 59, tzinfo=timezone.utc), 0),
    (datetime(2026, 12, 16, 16, 0, tzinfo=timezone.utc), 1),
    (datetime(2026, 12, 17, 16, 0, tzinfo=timezone.utc), 2),
])
def test_overdue_days_use_manila_calendar_not_24_hour_blocks(returned, days):
    from app.services.borrows import overdue_days

    due = datetime(2026, 12, 15, 16, 0, tzinfo=timezone.utc)
    assert overdue_days(due, returned) == days
