"""Guarded Libris_Test coverage for Librarian reads and loan counts."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, current_principal
from app.main import app
from app.models.account import Account
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.librarian import Librarian
from app.models.student import Student
from app.tests.test_staff_auth_integration import full_login, staff_case


def require_librarian_read_routines(connection):
    rows = connection.exec_driver_sql(
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
        "p.proretset, p.prorettype = 'public.librarian'::regtype "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.oid IN "
        "(to_regprocedure('public.get_librarian(integer)'), "
        "to_regprocedure('public.get_librarians()'))"
    ).all()
    expected = {"get_librarian": ("p_librarian_id integer", True, True),
                "get_librarians": ("", True, True)}
    if len(rows) != 2 or any(expected.get(name) != (args, retset, retlibrarian)
                             for name, args, retset, retlibrarian in rows):
        raise RuntimeError("Libris_Test requires approved librarian-read routine signatures")


def test_librarian_read_guard_rejects_missing_routines_before_writes():
    class Connection:
        def exec_driver_sql(self, sql):
            assert sql.startswith("SELECT")
            return type("Result", (), {"all": lambda self: []})()

    with pytest.raises(RuntimeError, match="librarian-read routine signatures"):
        require_librarian_read_routines(Connection())


@pytest.fixture
def librarian_routines(test_engine):
    with test_engine.connect() as connection:
        require_librarian_read_routines(connection)


@pytest.fixture
def librarian_directory_case(staff_case):
    engine, staff_account_id, email, password, secret, _ = staff_case
    batch = uuid4().hex
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        accounts = [
            Account(email=f"lread-{batch}-{suffix}@example.test",
                    password_hash="synthetic-hash", account_type="Staff",
                    is_active=active, must_change_password=pending)
            for suffix, active, pending in [
                ("a", True, False), ("b", False, True),
                ("c", True, True), ("d", False, False),
            ]
        ]
        student_account = Account(email=f"lread-{batch}-student@example.test",
                                  password_hash="synthetic-hash", account_type="Student",
                                  is_active=True, email_verified_at=now)
        db.add_all([*accounts, student_account])
        db.flush()
        profiles = [
            Librarian(account_id=account.account_id, first_name=f"{first}{batch}",
                      last_name="Reader", role="Librarian",
                      deleted_at=now if first == "Delta" else None)
            for account, first in zip(accounts, ("Alpha", "Beta", "Gamma", "Delta"))
        ]
        student = Student(account_id=student_account.account_id,
                          first_name="Synthetic", last_name="Borrower")
        db.add_all([*profiles, student])
        db.flush()
        assert all(profile.librarian_id >= 1209022 for profile in profiles)
        books = [Book(title=f"Librarian API {batch} {i}", author="Synthetic",
                      category="Testing", status="Borrowed" if i != 2 else "Available")
                 for i in range(4)]
        db.add_all(books)
        db.flush()
        borrows = [
            Borrow(student_id=student.student_id, book_id=books[0].book_id,
                   processed_by_id=profiles[0].librarian_id, status="active",
                   request_date=now, borrow_date=now, approved_date=now,
                   due_date=now + timedelta(days=7)),
            Borrow(student_id=student.student_id, book_id=books[1].book_id,
                   processed_by_id=profiles[0].librarian_id, status="returned",
                   request_date=now, borrow_date=now - timedelta(days=10),
                   approved_date=now - timedelta(days=10),
                   due_date=now - timedelta(days=3), return_date=now - timedelta(days=2)),
            Borrow(student_id=student.student_id, book_id=books[2].book_id,
                   processed_by_id=profiles[0].librarian_id, status="rejected",
                   request_date=now, rejected_date=now),
            Borrow(student_id=student.student_id, book_id=books[3].book_id,
                   processed_by_id=profiles[2].librarian_id, status="active",
                   request_date=now, borrow_date=now, approved_date=now,
                   due_date=now + timedelta(days=7)),
        ]
        db.add_all(borrows)
        ids = {
            "accounts": [a.account_id for a in accounts] + [student_account.account_id],
            "librarians": [l.librarian_id for l in profiles],
            "student": student.student_id,
            "books": [book.book_id for book in books],
        }
        db.commit()
    try:
        yield engine, email, password, secret, batch, ids
    finally:
        with engine.begin() as connection:
            connection.execute(delete(Borrow).where(Borrow.student_id == ids["student"]))
            connection.execute(delete(Book).where(Book.book_id.in_(ids["books"])))
            connection.execute(delete(Student).where(Student.student_id == ids["student"]))
            connection.execute(delete(Librarian).where(
                Librarian.librarian_id.in_(ids["librarians"])
            ))
            connection.execute(delete(Account).where(Account.account_id.in_(ids["accounts"])))


@pytest.mark.db_integration
def test_regular_librarian_reads_only_own_profile_after_full_login(
    librarian_routines, staff_case,
):
    engine, account_id, email, password, secret, _ = staff_case
    with TestClient(app) as client:
        full_login(client, email, password, secret)
        own = client.get("/librarians/me")
        assert own.status_code == 200
        item = own.json()
        with Session(engine) as db:
            expected_id = db.scalar(select(Librarian.librarian_id).where(
                Librarian.account_id == account_id
            ))
        assert item["librarian_id"] == expected_id and item["email"] == email
        assert item["processed_loan_count"] == 0
        assert set(item) == {"librarian_id", "first_name", "last_name", "email", "role",
                             "created_at", "must_change_password", "processed_loan_count"}
        assert client.get("/librarians").status_code == 403
        assert client.get(f"/librarians/{expected_id}").status_code == 403
        assert client.get("/librarians/1209021").status_code == 403


@pytest.mark.db_integration
def test_superlibrarian_directory_filters_counts_and_protects_reserved_identity(
    librarian_routines, librarian_directory_case,
):
    engine, _, _, _, batch, ids = librarian_directory_case
    with Session(engine) as db:
        reserved_before = db.get(Librarian, 1209021)
        reserved_id = reserved_before.account_id if reserved_before else None

    def reserved_super():
        return Principal(
            account=SimpleNamespace(account_type="Staff", is_active=True,
                                    email_verified_at=None, must_change_password=False,
                                    mfa_enabled=True),
            profile=SimpleNamespace(librarian_id=1209021, role="Superlibrarian"),
            role="Superlibrarian", scope="full", session=SimpleNamespace(),
        )

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[current_principal] = reserved_super
    try:
        with TestClient(app) as client:
            response = client.get("/librarians", params={"q": batch})
            assert response.status_code == 200
            page = response.json()
            assert (page["total"], page["limit"], page["offset"]) == (2, 20, 0)
            assert [item["librarian_id"] for item in page["items"]] == [
                ids["librarians"][0], ids["librarians"][2]
            ]
            assert [item["processed_loan_count"] for item in page["items"]] == [2, 1]
            assert page["items"][2:] == []
            assert page["items"][1]["must_change_password"] is True
            assert page["items"][0]["role"] == "Librarian"
            assert page["items"][0]["is_active"] is True
            assert "account_id" not in page["items"][0]
            assert "mfa_secret" not in page["items"][0]
            assert client.get("/librarians", params={"q": batch + "%"}).json()["total"] == 0
            assert client.get("/librarians", params={
                "q": str(ids["librarians"][0])
            }).json()["total"] == 1
            assert client.get("/librarians", params={
                "q": f"lread-{batch}-a@"
            }).json()["total"] == 1
            second = client.get("/librarians", params={
                "q": batch, "limit": 1, "offset": 1
            }).json()
            assert second["total"] == 2
            assert [item["librarian_id"] for item in second["items"]] == [
                ids["librarians"][2]
            ]
            inactive = client.get("/librarians", params={
                "q": batch, "is_active": False
            }).json()
            assert [item["librarian_id"] for item in inactive["items"]] == [
                ids["librarians"][1]
            ]
            assert inactive["items"][0]["processed_loan_count"] == 0
            assert client.get(f"/librarians/{ids['librarians'][1]}").json()["is_active"] is False
            assert client.get(f"/librarians/{ids['librarians'][3]}").status_code == 404
            assert client.get("/librarians/2147483647").status_code == 404
            assert client.get("/librarians", params={
                "q": batch, "role": "Superlibrarian"
            }).json()["total"] == 0
            super_list = client.get("/librarians", params={
                "role": "Superlibrarian"
            }).json()
            assert all(item["librarian_id"] == 1209021 for item in super_list["items"])
            assert len(super_list["items"]) <= 1
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)

    with Session(engine) as db:
        reserved_after = db.get(Librarian, 1209021)
        assert (reserved_after.account_id if reserved_after else None) == reserved_id
