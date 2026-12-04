"""Guarded Libris_Test coverage for all borrowing statuses and historical joins."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.main import app
from app.models.account import Account
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.librarian import Librarian
from app.models.student import Student
from app.tests.test_staff_auth_integration import full_login, staff_case
from app.tests.test_student_auth_integration import (
    ORIGIN, PASSWORD, student_case, verified_student,
)


def require_borrow_read_routines(connection):
    rows = connection.exec_driver_sql(
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
        "p.proretset, p.prorettype = 'public.borrow'::regtype "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.oid IN "
        "(to_regprocedure('public.get_borrow(integer)'), "
        "to_regprocedure('public.get_borrows()'), "
        "to_regprocedure('public.get_student_borrows(integer)'))"
    ).all()
    expected = {
        "get_borrow": ("p_borrow_id integer", True, True),
        "get_borrows": ("", True, True),
        "get_student_borrows": ("p_student_id integer", True, True),
    }
    if len(rows) != 3 or any(
        expected.get(name) != (args, retset, retborrow)
        for name, args, retset, retborrow in rows
    ):
        raise RuntimeError("Libris_Test requires approved borrow-read routine signatures")


def test_borrow_routine_guard_rejects_missing_signatures_before_writes():
    class Connection:
        def exec_driver_sql(self, sql):
            assert sql.startswith("SELECT")
            return type("Result", (), {"all": lambda self: []})()

    with pytest.raises(RuntimeError, match="borrow-read routine signatures"):
        require_borrow_read_routines(Connection())


@pytest.fixture
def borrow_routines(test_engine):
    with test_engine.connect() as connection:
        require_borrow_read_routines(connection)


@pytest.fixture
def borrow_case(borrow_routines, staff_case):
    engine, _, email, password, secret, _ = staff_case
    batch = uuid4().hex
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        staff_id = db.scalar(select(Librarian.librarian_id).join(
            Account, Account.account_id == Librarian.account_id
        ).where(Account.email == email))
        accounts = [
            Account(email=f"borrow-read-{batch}-{i}@example.test",
                    password_hash="synthetic-hash", account_type=type_,
                    is_active=False if i == 1 else True,
                    email_verified_at=now if type_ == "Student" else None)
            for i, type_ in enumerate(("Student", "Student", "Staff"))
        ]
        db.add_all(accounts)
        db.flush()
        students = [
            Student(account_id=accounts[i].account_id, first_name=f"Reader{i}",
                    last_name=batch)
            for i in (0, 1)
        ]
        former = Librarian(account_id=accounts[2].account_id, first_name="Former",
                           last_name="Processor", role="Librarian", deleted_at=now)
        db.add_all([*students, former])
        db.flush()
        assert former.librarian_id >= 1209022
        books = [
            Book(title=f"Borrow API {batch} {i}", author=f"Writer{i}",
                 category="Testing", status="Available",
                 deleted_at=now if i == 2 else None)
            for i in range(6)
        ]
        db.add_all(books)
        db.flush()
        borrows = [
            Borrow(student_id=students[0].student_id, book_id=books[0].book_id,
                   status="pending", request_date=now - timedelta(days=5)),
            Borrow(student_id=students[0].student_id, book_id=books[1].book_id,
                   processed_by_id=staff_id, status="active",
                   request_date=now - timedelta(days=4),
                   borrow_date=now - timedelta(days=3),
                   approved_date=now - timedelta(days=3),
                   due_date=now + timedelta(days=11)),
            Borrow(student_id=students[0].student_id, book_id=books[2].book_id,
                   processed_by_id=former.librarian_id, status="returned",
                   request_date=now - timedelta(days=3),
                   borrow_date=now - timedelta(days=2),
                   approved_date=now - timedelta(days=2),
                   due_date=now + timedelta(days=12), return_date=now),
            Borrow(student_id=students[0].student_id, book_id=books[3].book_id,
                   status="cancelled", request_date=now - timedelta(days=2),
                   cancelled_date=now),
            Borrow(student_id=students[0].student_id, book_id=books[4].book_id,
                   processed_by_id=staff_id, status="rejected",
                   request_date=now - timedelta(days=1),
                   rejected_date=now, rejection_reason="Not available"),
            Borrow(student_id=students[1].student_id, book_id=books[5].book_id,
                   status="pending", request_date=now),
        ]
        db.add_all(borrows)
        db.flush()
        ids = {
            "accounts": [a.account_id for a in accounts],
            "students": [s.student_id for s in students],
            "books": [b.book_id for b in books],
            "borrows": [b.borrow_id for b in borrows],
            "former": former.librarian_id,
        }
        db.commit()
    try:
        yield engine, email, password, secret, batch, ids
    finally:
        with engine.begin() as connection:
            connection.execute(delete(Borrow).where(Borrow.borrow_id.in_(ids["borrows"])))
            connection.execute(delete(Book).where(Book.book_id.in_(ids["books"])))
            connection.execute(delete(Librarian).where(Librarian.librarian_id == ids["former"]))
            connection.execute(delete(Student).where(Student.student_id.in_(ids["students"])))
            connection.execute(delete(Account).where(Account.account_id.in_(ids["accounts"])))


@pytest.mark.db_integration
def test_overdue_summary_counts_active_loans_by_manila_day(borrow_case):
    engine, email, password, secret, _, ids = borrow_case
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    # One loan is due yesterday locally, one today; only the former is overdue.
    with Session(engine) as db:
        db.get(Borrow, ids["borrows"][1]).due_date = datetime.combine(
            today - timedelta(days=1), datetime.min.time(), ZoneInfo("Asia/Manila")
        ).astimezone(timezone.utc)
        db.get(Borrow, ids["borrows"][1]).borrow_date = datetime.now(timezone.utc) - timedelta(days=15)
        db.commit()
    with TestClient(app) as client:
        full_login(client, email, password, secret)
        summary = client.get("/borrows/overdue-summary")
        assert summary.status_code == 200
        payload = summary.json()
        assert payload["as_of_date"] == today.isoformat()
        assert payload["total"] >= 1
        assert ids["borrows"][1] in [item["borrow_id"] for item in payload["items"]]
        assert ids["borrows"][2] not in [item["borrow_id"] for item in payload["items"]]
        assert len(payload["items"]) <= 5


@pytest.mark.db_integration
def test_staff_reads_five_statuses_historical_book_and_processor_and_filtered_pages(borrow_case):
    _, email, password, secret, batch, ids = borrow_case
    with TestClient(app) as client:
        full_login(client, email, password, secret)
        page = client.get("/borrows", params={"q": batch}).json()
        assert page["total"] == 6
        assert [row["status"] for row in page["items"]] == [
            "pending", "rejected", "cancelled", "returned", "active", "pending"
        ]
        assert page["items"][0]["student"]["email"] == f"borrow-read-{batch}-1@example.test"
        assert page["items"][3]["book"]["is_deleted"] is True
        assert page["items"][3]["book"]["title"] == f"Borrow API {batch} 2"
        assert page["items"][3]["librarian"]["is_deleted"] is True
        assert page["items"][3]["librarian"]["first_name"] == "Former"
        assert page["items"][1]["rejection_reason"] == "Not available"
        assert page["items"][2]["cancelled_date"] is not None
        assert page["items"][5]["due_date"] is None
        assert "password_hash" not in str(page) and "account_id" not in str(page)
        assert client.get("/borrows", params={"q": batch + "%"}).json()["total"] == 0
        assert client.get("/borrows", params={
            "q": f"borrow-read-{batch}-0@"
        }).json()["total"] == 5
        assert client.get("/borrows", params={
            "q": str(ids["borrows"][3])
        }).json()["total"] >= 1
        filtered = client.get("/borrows", params={
            "student_id": ids["students"][0], "status": "returned",
        }).json()
        assert filtered["total"] == 1
        assert filtered["items"][0]["borrow_id"] == ids["borrows"][2]
        exact_copy = client.get("/borrows", params={
            "book_id": ids["books"][1], "status": "active",
        }).json()
        assert exact_copy["total"] == 1
        assert [row["borrow_id"] for row in exact_copy["items"]] == [ids["borrows"][1]]
        assert client.get("/borrows", params={"book_id": ids["books"][0], "status": "active"}).json()["total"] == 0
        second = client.get("/borrows", params={
            "q": batch, "limit": 2, "offset": 2
        }).json()
        assert second["total"] == 6
        assert [row["borrow_id"] for row in second["items"]] == [
            ids["borrows"][3], ids["borrows"][2]
        ]
        detail = client.get(f"/borrows/{ids['borrows'][2]}")
        assert detail.status_code == 200
        assert detail.json()["librarian"]["librarian_id"] == ids["former"]
        assert client.get("/borrows/2147483647").status_code == 404


@pytest.mark.db_integration
def test_student_owns_mine_and_detail_without_staff_email(borrow_routines, verified_student):
    engine, client, email, _ = verified_student
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        student_id = db.scalar(select(Student.student_id).join(
            Account, Account.account_id == Student.account_id
        ).where(Account.email == email))
        other_account = Account(email=f"borrow-read-peer-{uuid4().hex}@example.test",
                                password_hash="synthetic-hash", account_type="Student",
                                is_active=False, email_verified_at=now)
        db.add(other_account)
        db.flush()
        peer = Student(account_id=other_account.account_id, first_name="Other",
                       last_name="Reader")
        db.add(peer)
        db.flush()
        books = [
            Book(title=f"Owned Borrow {uuid4().hex}", author="Synthetic",
                 category="Testing") for _ in range(2)
        ]
        db.add_all(books)
        db.flush()
        own = Borrow(student_id=student_id, book_id=books[0].book_id,
                     status="cancelled", request_date=now, cancelled_date=now)
        another = Borrow(student_id=peer.student_id, book_id=books[1].book_id,
                         status="rejected", request_date=now,
                         rejected_date=now, rejection_reason="Private")
        db.add_all([own, another])
        db.flush()
        own_id, other_id = own.borrow_id, another.borrow_id
        peer_id, account_id = peer.student_id, other_account.account_id
        book_ids = [book.book_id for book in books]
        db.commit()
    try:
        assert client.post("/auth/login", json={
            "email": email, "password": PASSWORD,
        }, headers=ORIGIN).status_code == 200
        mine = client.get("/borrows/mine")
        assert mine.status_code == 200
        assert [item["borrow_id"] for item in mine.json()["items"]] == [own_id]
        assert mine.json()["total"] == 1
        assert "email" not in mine.text
        assert client.get("/borrows/mine", params={"status": "returned"}).json()["total"] == 0
        assert client.get("/borrows/mine", params={
            "q": "Other"
        }).json()["total"] == 0
        assert client.get(f"/borrows/{own_id}").json()["status"] == "cancelled"
        assert client.get(f"/borrows/{other_id}").status_code == 404
        assert client.get("/borrows").status_code == 403
    finally:
        with engine.begin() as connection:
            connection.execute(delete(Borrow).where(Borrow.borrow_id.in_([own_id, other_id])))
            connection.execute(delete(Book).where(Book.book_id.in_(book_ids)))
            connection.execute(delete(Student).where(Student.student_id == peer_id))
            connection.execute(delete(Account).where(Account.account_id == account_id))
