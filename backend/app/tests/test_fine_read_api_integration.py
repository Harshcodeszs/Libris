"""Guarded Libris_Test Fine history, ownership, totals and estimate coverage."""

from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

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
from app.tests.test_borrow_read_api_integration import borrow_case, borrow_routines
from app.tests.test_staff_auth_integration import full_login, staff_case
from app.tests.test_student_auth_integration import (
    ORIGIN, PASSWORD, student_case, verified_student,
)


def require_fine_read_routines(connection):
    rows = connection.exec_driver_sql(
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
        "p.proretset, p.prorettype = 'public.fine'::regtype "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.oid IN "
        "(to_regprocedure('public.get_fine(integer)'), "
        "to_regprocedure('public.get_fines()'), "
        "to_regprocedure('public.get_student_fines(integer)'))"
    ).all()
    expected = {
        "get_fine": ("p_fine_id integer", True, True),
        "get_fines": ("", True, True),
        "get_student_fines": ("p_student_id integer", True, True),
    }
    if len(rows) != 3 or any(
        expected.get(name) != (args, retset, retfine)
        for name, args, retset, retfine in rows
    ):
        raise RuntimeError("Libris_Test requires approved fine-read routine signatures")


def test_fine_guard_rejects_missing_signatures_without_writes():
    class Connection:
        def exec_driver_sql(self, query):
            assert query.startswith("SELECT")
            return type("Result", (), {"all": lambda self: []})()

    with pytest.raises(RuntimeError, match="fine-read routine signatures"):
        require_fine_read_routines(Connection())


@pytest.fixture
def fine_routines(test_engine):
    with test_engine.connect() as connection:
        require_fine_read_routines(connection)


@pytest.fixture
def fine_case(fine_routines, borrow_case):
    engine, email, password, secret, batch, ids = borrow_case
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    due_date = today - timedelta(days=2)
    due = datetime.combine(due_date, time(23, 30), ZoneInfo("Asia/Manila"))
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        new_books = [
            Book(title=f"Fine API {batch} {i}", author="Fine Writer",
                 category="Testing", status="Borrowed")
            for i in range(3)
        ]
        db.add_all(new_books)
        db.flush()
        new_borrows = [
            Borrow(student_id=ids["students"][0], book_id=book.book_id,
                   status="active", request_date=due - timedelta(days=14),
                   processed_by_id=ids["former"], borrow_date=due - timedelta(days=14),
                   approved_date=due - timedelta(days=14), due_date=due)
            for book in new_books
        ]
        db.add_all(new_borrows)
        db.flush()
        fines = [
            Fine(student_id=ids["students"][0], borrow_id=ids["borrows"][2],
                 reason="Overdue", amount=Decimal("10.00"), status="unpaid",
                 issued_date=today - timedelta(days=3)),
            Fine(student_id=ids["students"][0], borrow_id=ids["borrows"][2],
                 reason="Damaged", amount=Decimal("7.25"), status="paid",
                 paid_date=today - timedelta(days=1), issued_date=today - timedelta(days=2),
                 settled_by=ids["former"]),
            Fine(student_id=ids["students"][0], borrow_id=ids["borrows"][2],
                 reason="Lost", amount=Decimal("3.50"), status="waived",
                 waived_date=today, issued_date=today - timedelta(days=1),
                 settled_by=ids["former"]),
            Fine(student_id=ids["students"][0], reason="Damaged", amount=Decimal("4.75"),
                 status="unpaid", issued_date=today),
            Fine(student_id=ids["students"][1], reason="Lost", amount=Decimal("20.00"),
                 status="unpaid", issued_date=today),
            Fine(student_id=ids["students"][0], borrow_id=new_borrows[1].borrow_id,
                 reason="Damaged", amount=Decimal("1.00"), status="unpaid",
                 issued_date=today),
            Fine(student_id=ids["students"][0], borrow_id=new_borrows[2].borrow_id,
                 reason="Overdue", amount=Decimal("5.00"), status="unpaid",
                 issued_date=today),
        ]
        db.add_all(fines)
        db.flush()
        new_ids = {
            "books": [item.book_id for item in new_books],
            "borrows": [item.borrow_id for item in new_borrows],
            "fines": [item.fine_id for item in fines],
        }
        db.commit()
    try:
        yield engine, email, password, secret, batch, ids, new_ids, today
    finally:
        with engine.begin() as connection:
            connection.execute(delete(Fine).where(Fine.fine_id.in_(new_ids["fines"])))
            connection.execute(delete(Borrow).where(Borrow.borrow_id.in_(new_ids["borrows"])))
            connection.execute(delete(Book).where(Book.book_id.in_(new_ids["books"])))


@pytest.mark.db_integration
def test_staff_fines_keep_manual_multiple_related_and_soft_deleted_history(fine_case):
    _, email, password, secret, batch, ids, new_ids, _ = fine_case
    with TestClient(app) as client:
        full_login(client, email, password, secret)
        page = client.get("/fines", params={"q": batch})
        assert page.status_code == 200
        data = page.json()
        assert data["total"] == 7
        assert [item["fine_id"] for item in data["items"] if
                item["borrow_id"] == ids["borrows"][2]] == new_ids["fines"][:3][::-1]
        manual = next(item for item in data["items"] if item["fine_id"] == new_ids["fines"][3])
        assert manual["borrow"] is None and manual["book"] is None
        historical = client.get(f"/fines/{new_ids['fines'][1]}").json()
        assert historical["book"]["is_deleted"] is True
        assert historical["book"]["title"] == f"Borrow API {batch} 2"
        assert historical["borrow"]["processor"]["is_deleted"] is True
        assert historical["settled_by_librarian"]["is_deleted"] is True
        assert historical["amount"] == "7.25"
        assert data["recorded_totals"] == {
            "unpaid": "40.75", "paid": "7.25", "waived": "3.50",
            "unpaid_count": 5, "paid_count": 1, "waived_count": 1,
        }
        assert "password_hash" not in str(data) and "account_id" not in str(data)
        assert client.get("/fines", params={"q": batch + "%"}).json()["total"] == 0
        assert client.get("/fines", params={"q": f"borrow-read-{batch}-0@"}).json()["total"] == 6
        filtered = client.get("/fines", params={
            "student_id": ids["students"][0], "status": "paid", "reason": "Damaged",
        }).json()
        assert filtered["total"] == 1
        assert filtered["items"][0]["fine_id"] == new_ids["fines"][1]
        assert filtered["recorded_totals"]["unpaid"] == "20.75"
        second = client.get("/fines", params={"q": batch, "limit": 1, "offset": 1}).json()
        assert second["total"] == 7
        assert len(second["items"]) == 1
        assert client.get("/fines/2147483647").status_code == 404


@pytest.mark.db_integration
def test_estimates_ignore_recorded_overdue_but_not_damaged_and_never_write_fines(fine_case):
    engine, email, password, secret, batch, ids, new_ids, today = fine_case
    with TestClient(app) as client:
        full_login(client, email, password, secret)
        page = client.get("/fines/overdue-estimates", params={
            "student_id": ids["students"][0],
        })
        assert page.status_code == 200
        data = page.json()
        assert data["as_of_date"] == today.isoformat()
        assert data["total"] == 2
        assert data["estimated_total"] == "20.00"
        assert {item["borrow"]["borrow_id"] for item in data["items"]} == set(new_ids["borrows"][:2])
        assert all(item["days_late"] == 2 and item["daily_rate"] == "5.00"
                   and item["estimated_amount"] == "10.00" for item in data["items"])
        assert all(item["book"]["title"].startswith(f"Fine API {batch}") for item in data["items"])
        assert client.get("/fines/overdue-estimates", params={
            "student_id": ids["students"][1],
        }).json()["total"] == 0
        paged = client.get("/fines/overdue-estimates", params={
            "student_id": ids["students"][0], "limit": 1, "offset": 1,
        }).json()
        assert (paged["total"], paged["estimated_total"], len(paged["items"])) == (2, "20.00", 1)
    with Session(engine) as db:
        assert db.scalar(select(Fine).where(
            Fine.borrow_id == new_ids["borrows"][0]
        )) is None


@pytest.mark.db_integration
def test_student_fines_and_estimates_are_owned_and_private(fine_routines, verified_student):
    engine, client, email, _ = verified_student
    now = datetime.now(timezone.utc)
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    with Session(engine) as db:
        student_id = db.scalar(select(Student.student_id).join(
            Account, Student.account_id == Account.account_id
        ).where(Account.email == email))
        peer_account = Account(email=f"fine-read-peer-{uuid4().hex}@example.test",
                               password_hash="synthetic-hash", account_type="Student",
                               email_verified_at=now, is_active=False)
        db.add(peer_account)
        db.flush()
        peer = Student(account_id=peer_account.account_id,
                       first_name="Other", last_name="Student")
        db.add(peer)
        db.flush()
        book = Book(title=f"Fine owned {uuid4().hex}", author="Test",
                    category="Testing", status="Borrowed")
        peer_book = Book(title=f"Fine peer {uuid4().hex}", author="Test",
                         category="Testing")
        db.add_all([book, peer_book])
        db.flush()
        due = now - timedelta(days=3)
        borrow = Borrow(student_id=student_id, book_id=book.book_id, status="active",
                        request_date=due - timedelta(days=14),
                        borrow_date=due - timedelta(days=14),
                        approved_date=due - timedelta(days=14), due_date=due)
        # Active loans need a real processor; use a synthetic regular Staff account.
        staff_account = Account(email=f"fine-read-staff-{uuid4().hex}@example.test",
                                password_hash="synthetic-hash", account_type="Staff")
        db.add(staff_account)
        db.flush()
        staff_profile = Librarian(account_id=staff_account.account_id,
                                  first_name="Synthetic", last_name="Staff", role="Librarian")
        db.add(staff_profile)
        db.flush()
        borrow.processed_by_id = staff_profile.librarian_id
        peer_borrow = Borrow(student_id=peer.student_id, book_id=peer_book.book_id,
                             status="pending", request_date=now)
        db.add_all([borrow, peer_borrow])
        db.flush()
        own = Fine(student_id=student_id, reason="Damaged", amount=Decimal("2.50"),
                   status="unpaid", issued_date=today)
        other = Fine(student_id=peer.student_id, reason="Lost", amount=Decimal("9.00"),
                     status="unpaid", issued_date=today)
        mismatched = Fine(student_id=student_id, borrow_id=peer_borrow.borrow_id,
                          reason="Damaged", amount=Decimal("1.00"),
                          status="unpaid", issued_date=today)
        db.add_all([own, other, mismatched])
        db.flush()
        own_id, other_id, mismatch_id = own.fine_id, other.fine_id, mismatched.fine_id
        borrow_id, peer_borrow_id = borrow.borrow_id, peer_borrow.borrow_id
        book_id, peer_book_id = book.book_id, peer_book.book_id
        peer_id, account_id = peer.student_id, peer_account.account_id
        staff_id, staff_account_id = staff_profile.librarian_id, staff_account.account_id
        db.commit()
    try:
        assert client.post("/auth/login", json={
            "email": email, "password": PASSWORD,
        }, headers=ORIGIN).status_code == 200
        own_list = client.get("/fines/mine")
        assert own_list.status_code == 200
        assert [item["fine_id"] for item in own_list.json()["items"]] == [own_id]
        assert own_list.json()["recorded_totals"]["unpaid"] == "2.50"
        assert "email" not in own_list.text
        assert client.get(f"/fines/{own_id}").status_code == 200
        assert client.get(f"/fines/{other_id}").status_code == 404
        assert client.get(f"/fines/{mismatch_id}").status_code == 404
        assert client.get("/fines").status_code == 403
        estimates = client.get("/fines/mine/overdue-estimates")
        assert estimates.status_code == 200
        assert estimates.json()["total"] == 1
        assert estimates.json()["items"][0]["borrow"]["borrow_id"] == borrow_id
        assert "email" not in estimates.text
    finally:
        with engine.begin() as connection:
            connection.execute(delete(Fine).where(Fine.fine_id.in_([own_id, other_id, mismatch_id])))
            connection.execute(delete(Borrow).where(Borrow.borrow_id.in_(
                [borrow_id, peer_borrow_id]
            )))
            connection.execute(delete(Book).where(Book.book_id.in_(
                [book_id, peer_book_id]
            )))
            connection.execute(delete(Student).where(Student.student_id == peer_id))
            connection.execute(delete(Account).where(Account.account_id == account_id))
            connection.execute(delete(Librarian).where(Librarian.librarian_id == staff_id))
            connection.execute(delete(Account).where(Account.account_id == staff_account_id))
