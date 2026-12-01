"""Guarded Libris_Test Student self-profile updates with real sessions."""

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, current_principal
from app.main import app
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.models.student import Student
from app.tests.test_student_auth_integration import (
    ORIGIN, PASSWORD, student_case, verified_student,
)


def require_student_write_routine(connection):
    rows = connection.exec_driver_sql(
        "SELECT pg_get_function_identity_arguments(p.oid), p.proretset, "
        "p.prorettype = 'public.student'::regtype "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.oid = "
        "to_regprocedure('public.update_student_profile(integer,text,text,text)')"
    ).all()
    if rows != [(
        "p_student_id integer, p_first_name text, p_last_name text, p_contact_number text",
        False, True,
    )]:
        raise RuntimeError("Libris_Test requires approved student-write routine signature")


def test_student_write_guard_rejects_missing_routine_without_writes():
    class Connection:
        def exec_driver_sql(self, statement):
            assert statement.startswith("SELECT")
            return SimpleNamespace(all=lambda: [])

    with pytest.raises(RuntimeError, match="student-write routine signature"):
        require_student_write_routine(Connection())


@pytest.fixture
def write_case(verified_student):
    engine, client, email, _ = verified_student
    with engine.connect() as connection:
        require_student_write_routine(connection)
    login = client.post("/auth/login", json={
        "email": email, "password": PASSWORD,
    }, headers=ORIGIN)
    assert login.status_code == 200 and login.json()["next_step"] == "full"
    return engine, client, email


def headers(client):
    return {**ORIGIN, "x-csrf-token": client.cookies.get("lblms_csrf")}


def update(client, phone="+63 917 123 4568"):
    return client.put("/students/me", json={
        "first_name": "  Emilia  ", "last_name": "  Reyes  ",
        "contact_number": phone,
    }, headers=headers(client))


@pytest.mark.db_integration
@pytest.mark.parametrize("phone", [
    "+63 917 123 4568", "0917-123-4568",
])
def test_update_normalizes_registration_phone_formats_and_preserves_account(write_case, phone):
    engine, client, email = write_case
    before = client.get("/students/me").json()
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        original_hash = account.password_hash
        session_ids = db.scalars(select(AuthSession.session_id).where(
            AuthSession.account_id == account.account_id, AuthSession.revoked_at.is_(None),
        )).all()
    response = update(client, phone)
    assert response.status_code == 200
    body = response.json()
    assert (body["first_name"], body["last_name"], body["contact_number"]) == (
        "Emilia", "Reyes", "09171234568",
    )
    assert body["student_id"] == before["student_id"]
    assert body["max_loan"] == before["max_loan"] == 5
    assert body["email"] == before["email"] == email
    assert body["email_verified"] is True
    assert "password_hash" not in body and "account_id" not in body
    assert client.get("/students/me").json() == body
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == email))
        assert account.password_hash == original_hash
        assert account.is_active and account.email_verified_at is not None
        assert all(db.get(AuthSession, sid).revoked_at is None for sid in session_ids)


@pytest.mark.db_integration
def test_update_does_not_write_another_students_profile(write_case):
    engine, client, email = write_case
    other_email = f"write-peer-{uuid4().hex}@example.test"
    with Session(engine) as db:
        other_account = Account(
            email=other_email, password_hash="synthetic-hash", account_type="Student",
            is_active=True, email_verified_at=datetime.now(timezone.utc),
        )
        db.add(other_account)
        db.flush()
        other = Student(
            account_id=other_account.account_id, first_name="Other",
            last_name="Student", contact_number="09171234569",
        )
        db.add(other)
        db.commit()
        other_id = other.student_id
        other_account_id = other_account.account_id
    try:
        response = update(client)
        assert response.status_code == 200
        with Session(engine) as db:
            assert db.get(Student, other_id).first_name == "Other"
        actual_id = response.json()["student_id"]
        with Session(engine) as db:
            my_account = db.scalar(select(Account).where(Account.email == email))
        app.dependency_overrides[current_principal] = lambda: Principal(
            account=SimpleNamespace(
                account_id=my_account.account_id, account_type="Student",
                email_verified_at=my_account.email_verified_at,
                must_change_password=False, mfa_enabled=False,
            ),
            profile=SimpleNamespace(student_id=other_id, account_id=other_account_id),
            role="Student", scope="full", session=SimpleNamespace(),
        )
        assert update(client).status_code == 403
        with Session(engine) as db:
            assert db.get(Student, other_id).first_name == "Other"
            assert db.get(Student, actual_id).first_name == "Emilia"
    finally:
        app.dependency_overrides.pop(current_principal, None)
        with engine.begin() as connection:
            connection.execute(delete(Student).where(Student.student_id == other_id))
            connection.execute(delete(Account).where(Account.account_id == other_account_id))


@pytest.mark.db_integration
def test_routine_failure_rolls_back_student_profile_change(write_case):
    engine, client, email = write_case
    before = client.get("/students/me").json()

    def reject_routine(connection, cursor, statement, parameters, context, executemany):
        if "update_student_profile" in statement:
            raise RuntimeError("Injected update routine failure")

    event.listen(engine, "before_cursor_execute", reject_routine)
    try:
        with pytest.raises(RuntimeError, match="Injected update routine failure"):
            update(client)
    finally:
        event.remove(engine, "before_cursor_execute", reject_routine)
    assert client.get("/students/me").json() == before


@pytest.mark.db_integration
def test_missing_profile_is_rejected_without_writing(write_case):
    engine, client, email = write_case
    with Session(engine) as db:
        my_account = db.scalar(select(Account).where(Account.email == email))
    app.dependency_overrides[current_principal] = lambda: Principal(
        account=SimpleNamespace(
            account_id=my_account.account_id, account_type="Student",
            email_verified_at=my_account.email_verified_at,
            must_change_password=False, mfa_enabled=False,
        ),
        profile=SimpleNamespace(student_id=999999999, account_id=my_account.account_id),
        role="Student", scope="full", session=SimpleNamespace(),
    )
    try:
        assert update(client).status_code == 404
    finally:
        app.dependency_overrides.pop(current_principal, None)
