"""Guarded Libris_Test coverage for Student profile reads and summaries."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.main import app
from app.models.account import Account
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.models.librarian import Librarian
from app.models.student import Student
from app.tests.test_staff_auth_integration import full_login, staff_case
from app.tests.test_student_auth_integration import (
    ORIGIN, PASSWORD, student_case, verified_student,
)


def require_student_read_routines(connection):
    rows = connection.exec_driver_sql(
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
        "p.proretset, p.prorettype = 'public.student'::regtype "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.oid IN "
        "(to_regprocedure('public.get_student(integer)'), to_regprocedure('public.get_students()'))"
    ).all()
    expected = {"get_student": ("p_student_id integer", True, True),
                "get_students": ("", True, True)}
    if len(rows) != 2 or any(expected.get(name) != (args, retset, retstudent)
                             for name, args, retset, retstudent in rows):
        raise RuntimeError("Libris_Test requires approved student-read routine signatures")


def test_student_read_routine_guard_rejects_missing_signatures_before_writes():
    class Connection:
        def exec_driver_sql(self, sql):
            assert sql.startswith("SELECT")
            return type("Result", (), {"all": lambda self: []})()

    with pytest.raises(RuntimeError, match="student-read routine signatures"):
        require_student_read_routines(Connection())


@pytest.fixture
def student_routines(test_engine):
    with test_engine.connect() as connection:
        require_student_read_routines(connection)


@pytest.fixture
def student_directory_case(staff_case):
    engine, staff_account_id, email, password, secret, _ = staff_case
    batch = uuid4().hex
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        staff_id = db.scalar(select(Librarian.librarian_id).where(
            Librarian.account_id == staff_account_id
        ))
        accounts = [
            Account(email=f"read-{batch}-a@example.test", password_hash="synthetic-hash",
                    account_type="Student", email_verified_at=now, is_active=True),
            Account(email=f"read-{batch}-b@example.test", password_hash="synthetic-hash",
                    account_type="Student", email_verified_at=None, is_active=False),
            Account(email=f"read-{batch}-c@example.test", password_hash="synthetic-hash",
                    account_type="Student", email_verified_at=now, is_active=True),
        ]
        db.add_all(accounts)
        db.flush()
        students = [
            Student(account_id=accounts[0].account_id, first_name=f"Alpha{batch}",
                    last_name="Reader", contact_number="09171234567"),
            Student(account_id=accounts[1].account_id, first_name=f"Beta{batch}",
                    last_name="Reader", contact_number=None),
            Student(account_id=accounts[2].account_id, first_name=f"Gamma{batch}",
                    last_name="Reader", contact_number=None),
        ]
        db.add_all(students)
        db.flush()
        books = [Book(title=f"Student API {batch} {index}", author="Synthetic",
                      category="Testing", status="Borrowed" if index < 2 else "Available")
                 for index in range(3)]
        db.add_all(books)
        db.flush()
        borrows = [
            Borrow(student_id=students[0].student_id, book_id=books[0].book_id,
                   processed_by_id=staff_id, status="active", request_date=now,
                   approved_date=now, borrow_date=now, due_date=now + timedelta(days=7)),
            Borrow(student_id=students[0].student_id, book_id=books[1].book_id,
                   processed_by_id=staff_id, status="returned", request_date=now,
                   approved_date=now, borrow_date=now - timedelta(days=9),
                   due_date=now - timedelta(days=2), return_date=now - timedelta(days=1)),
            Borrow(student_id=students[0].student_id, book_id=books[2].book_id,
                   status="pending", request_date=now),
        ]
        db.add_all(borrows)
        db.flush()
        fines = [
            Fine(student_id=students[0].student_id, borrow_id=borrows[0].borrow_id,
                 amount=Decimal("12.50"), reason="Damaged", status="unpaid"),
            Fine(student_id=students[0].student_id, borrow_id=borrows[0].borrow_id,
                 amount=Decimal("1.25"), reason="Lost", status="unpaid"),
            Fine(student_id=students[0].student_id, borrow_id=borrows[1].borrow_id,
                 amount=Decimal("100.00"), reason="Overdue", status="paid", paid_date=now.date()),
            Fine(student_id=students[1].student_id, amount=Decimal("8.00"),
                 reason="Damaged", status="unpaid"),
        ]
        db.add_all(fines)
        ids = {
            "accounts": [a.account_id for a in accounts],
            "students": [s.student_id for s in students],
            "books": [b.book_id for b in books],
            "borrows": [b.borrow_id for b in borrows],
        }
        db.commit()
    try:
        yield engine, email, password, secret, batch, ids
    finally:
        with engine.begin() as connection:
            connection.execute(delete(Fine).where(Fine.student_id.in_(ids["students"])))
            connection.execute(delete(Borrow).where(Borrow.borrow_id.in_(ids["borrows"])))
            connection.execute(delete(Book).where(Book.book_id.in_(ids["books"])))
            connection.execute(delete(Student).where(Student.student_id.in_(ids["students"])))
            connection.execute(delete(Account).where(Account.account_id.in_(ids["accounts"])))


@pytest.mark.db_integration
def test_student_self_read_is_owned_and_does_not_expose_account_secrets(
    student_routines, verified_student,
):
    engine, client, email, _ = verified_student
    assert client.post("/auth/login", json={"email": email, "password": PASSWORD},
                       headers=ORIGIN).status_code == 200
    response = client.get("/students/me")
    assert response.status_code == 200
    item = response.json()
    assert item["email"] == email
    assert item["first_name"] == "Ana"
    assert item["active_count"] == 0
    assert item["total_borrows"] == 0
    assert item["unpaid_total"] == "0.00"
    assert set(item) == {"student_id", "first_name", "last_name", "contact_number",
                         "email", "email_verified", "max_loan", "created_at",
                         "active_count", "total_borrows", "unpaid_total"}
    assert client.get(f"/students/{item['student_id']}").status_code == 403


@pytest.mark.db_integration
def test_staff_directory_filters_paginates_and_aggregates_without_multiplying_totals(
    student_routines, student_directory_case,
):
    _, email, password, secret, batch, ids = student_directory_case
    with TestClient(app) as client:
        full_login(client, email, password, secret)
        response = client.get("/students", params={"q": batch})
        assert response.status_code == 200
        page = response.json()
        assert (page["total"], page["limit"], page["offset"]) == (2, 20, 0)
        item = page["items"][0]
        assert item["student_id"] == ids["students"][0]
        assert (item["active_count"], item["total_borrows"], item["unpaid_total"]) == (
            1, 2, "13.75"
        )
        assert item["is_active"] is True and item["email_verified"] is True
        assert "password_hash" not in item and "account_id" not in item
        assert [student["student_id"] for student in page["items"]] == [
            ids["students"][0], ids["students"][2],
        ]
        assert client.get("/students", params={"q": f"read-{batch}-a@"}).json()["total"] == 1
        assert client.get("/students", params={"q": batch + "%"}).json()["total"] == 0
        assert client.get("/students", params={"q": str(ids["students"][0])}).json()["total"] == 1
        second_page = client.get(
            "/students", params={"q": batch, "limit": 1, "offset": 1}
        ).json()
        assert second_page["total"] == 2
        assert [student["student_id"] for student in second_page["items"]] == [
            ids["students"][2]
        ]
        assert second_page["items"][0]["unpaid_total"] == "0.00"
        inactive = client.get("/students", params={"q": batch, "is_active": False}).json()
        assert inactive["total"] == 1
        assert inactive["items"][0]["student_id"] == ids["students"][1]
        assert inactive["items"][0]["unpaid_total"] == "8.00"
        detail = client.get(f"/students/{ids['students'][1]}")
        assert detail.status_code == 200
        assert detail.json()["is_active"] is False
        assert client.get("/students/2147483647").status_code == 404
