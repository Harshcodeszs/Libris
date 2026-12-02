"""Opt-in lifecycle, eligibility, fine and locking coverage for local Libris_Test."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.main import app
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.models.student import Student
from app.tests.test_staff_auth_integration import full_login, staff_case


MANILA = ZoneInfo("Asia/Manila")
ORIGIN = "http://localhost:5173"
PASSWORD = "BorrowStudentPass123"
SIGNATURES = (
    "create_borrow(integer,integer)",
    "cancel_borrow_request(integer,integer)",
    "approve_borrow_request(integer,integer,timestamp with time zone,timestamp with time zone)",
    "reject_borrow_request(integer,integer,text)",
    "issue_desk_borrow(integer,integer,integer,timestamp with time zone,timestamp with time zone)",
    "return_borrow(integer,timestamp with time zone)",
    "set_book_status(integer,character varying)",
    "create_fine(integer,integer,numeric,character varying)",
)


def require_write_routines(connection):
    rows = connection.exec_driver_sql(
        "SELECT to_regprocedure('public.' || signature) FROM unnest("
        "CAST(%s AS text[])) AS signature",
        (list(SIGNATURES),),
    ).scalars().all()
    if len(rows) != len(SIGNATURES) or any(row is None for row in rows):
        raise RuntimeError("Libris_Test requires installed Borrow, Book and Fine write routines")


def headers(client):
    return {"Origin": ORIGIN, "x-csrf-token": client.cookies.get("lblms_csrf")}


@pytest.fixture
def borrowing_routines(test_engine):
    with test_engine.connect() as connection:
        require_write_routines(connection)  # Read-only guard before first synthetic write.
    return test_engine


@pytest.fixture
def borrow_write_case(borrowing_routines, staff_case):
    engine, _, staff_email, password, secret, _ = staff_case
    batch = uuid4().hex
    with Session(engine) as db:
        students = []
        for index in range(2):
            account = Account(
                email=f"borrow-write-{batch}-{index}@gmail.com",
                account_type="Student", password_hash=hash_password(PASSWORD),
                email_verified_at=datetime.now(timezone.utc),
            )
            db.add(account)
            db.flush()
            student = Student(account_id=account.account_id, first_name="Borrow",
                              last_name=f"Tester{index}")
            db.add(student)
            db.flush()
            students.append((account.account_id, student.student_id, account.email))
        books = [Book(title=f"Borrow write {batch} {index}",
                      author="Synthetic", category="Test") for index in range(9)]
        db.add_all(books)
        db.flush()
        ids = [book.book_id for book in books]
        db.commit()
    try:
        with TestClient(app) as staff, TestClient(app) as student, TestClient(app) as peer:
            full_login(staff, staff_email, password, secret)
            for client, identity in ((student, students[0]), (peer, students[1])):
                assert client.post("/auth/login", json={
                    "email": identity[2], "password": PASSWORD,
                }, headers={"Origin": ORIGIN}).status_code == 200
            yield engine, staff, student, peer, students, ids
    finally:
        with engine.begin() as connection:
            connection.execute(delete(Fine).where(Fine.borrow_id.in_(
                select(Borrow.borrow_id).where(Borrow.book_id.in_(ids))
            )))
            connection.execute(delete(Borrow).where(Borrow.book_id.in_(ids)))
            connection.execute(delete(Book).where(Book.book_id.in_(ids)))
            accounts = [account_id for account_id, _, _ in students]
            connection.execute(delete(AuthSession).where(AuthSession.account_id.in_(accounts)))
            connection.execute(delete(Student).where(Student.account_id.in_(accounts)))
            connection.execute(delete(Account).where(Account.account_id.in_(accounts)))


@pytest.mark.db_integration
def test_request_cancel_ownership_and_duplicate(borrow_write_case):
    engine, _, student, peer, students, books = borrow_write_case
    request = student.post("/borrows/requests", json={"book_id": books[0]},
                           headers=headers(student))
    assert request.status_code == 201, request.text
    item = request.json()
    assert item["status"] == "pending" and item["due_date"] is None
    assert item["student_id"] == students[0][1]
    assert item["book"]["status"] == "Available"
    borrow_id = item["borrow_id"]
    assert student.post("/borrows/requests", json={"book_id": books[0]},
                        headers=headers(student)).status_code == 409
    assert peer.post(f"/borrows/{borrow_id}/cancel",
                     headers=headers(peer)).status_code == 404
    assert student.post(f"/borrows/{borrow_id}/cancel",
                        headers=headers(student)).json()["status"] == "cancelled"
    assert student.post(f"/borrows/{borrow_id}/cancel",
                        headers=headers(student)).status_code == 409
    with Session(engine) as db:
        assert db.get(Book, books[0]).status == "Available"


@pytest.mark.db_integration
def test_approval_rejects_competitors_and_uses_manila_due_date(borrow_write_case):
    engine, staff, student, peer, students, books = borrow_write_case
    first = student.post("/borrows/requests", json={"book_id": books[0]},
                         headers=headers(student)).json()["borrow_id"]
    second = peer.post("/borrows/requests", json={"book_id": books[0]},
                       headers=headers(peer)).json()["borrow_id"]
    approved = staff.post(f"/borrows/{first}/approve", headers=headers(staff))
    assert approved.status_code == 200, approved.text
    body = approved.json()
    issue = datetime.fromisoformat(body["borrow_date"]).astimezone(MANILA)
    due = datetime.fromisoformat(body["due_date"]).astimezone(MANILA)
    assert due - issue == timedelta(days=14)
    assert body["processed_by_id"] == body["librarian"]["librarian_id"]
    with Session(engine) as db:
        competing = db.get(Borrow, second)
        assert competing.status == "rejected"
        assert competing.rejection_reason == "Copy issued to another borrower"
        assert competing.processed_by_id == body["processed_by_id"]
        assert db.get(Book, books[0]).status == "Borrowed"
    assert staff.post(f"/borrows/{second}/approve", headers=headers(staff)).status_code == 409
    assert staff.delete(f"/books/{books[0]}", headers=headers(staff)).status_code == 409


@pytest.mark.db_integration
def test_desk_reject_return_and_read_history(borrow_write_case):
    engine, staff, student, _, students, books = borrow_write_case
    pending = student.post("/borrows/requests", json={"book_id": books[1]},
                           headers=headers(student)).json()["borrow_id"]
    rejected = staff.post(f"/borrows/{pending}/reject",
                          json={"reason": "  Not available  "}, headers=headers(staff))
    assert rejected.status_code == 200 and rejected.json()["rejection_reason"] == "Not available"
    issued = staff.post("/borrows/desk", json={
        "student_id": students[0][1], "book_id": books[2],
    }, headers=headers(staff))
    assert issued.status_code == 201, issued.text
    row = issued.json()
    assert datetime.fromisoformat(row["due_date"]) - datetime.fromisoformat(
        row["borrow_date"]
    ) == timedelta(days=14)
    returned = staff.post(f"/borrows/{row['borrow_id']}/return", headers=headers(staff))
    assert returned.status_code == 200, returned.text
    assert returned.json()["status"] == "returned"
    assert staff.post(f"/borrows/{row['borrow_id']}/return",
                      headers=headers(staff)).status_code == 409
    with Session(engine) as db:
        assert db.get(Book, books[2]).status == "Available"
        assert db.scalar(select(Fine).where(Fine.borrow_id == row["borrow_id"])) is None
    assert student.get("/borrows/mine").status_code == 200
    assert staff.get(f"/borrows/{row['borrow_id']}").json()["status"] == "returned"


@pytest.mark.db_integration
def test_limits_unpaid_and_active_overdue_even_with_settled_fine(borrow_write_case):
    engine, staff, student, _, students, books = borrow_write_case
    student_id = students[0][1]
    for book_id in books[:5]:
        assert student.post("/borrows/requests", json={"book_id": book_id},
                            headers=headers(student)).status_code == 201
    assert student.post("/borrows/requests", json={"book_id": books[5]},
                        headers=headers(student)).status_code == 409
    assert staff.post("/borrows/desk", json={
        "student_id": student_id, "book_id": books[5],
    }, headers=headers(staff)).status_code == 409
    with Session(engine) as db:
        pending = db.scalar(select(Borrow).where(Borrow.student_id == student_id,
                                                  Borrow.book_id == books[0]))
        pending_id = pending.borrow_id
    assert staff.post(f"/borrows/{pending_id}/approve", headers=headers(staff)).status_code == 200
    with Session(engine) as db:
        active = db.get(Borrow, pending_id)
        active.borrow_date = datetime.now(timezone.utc) - timedelta(days=17)
        active.approved_date = active.borrow_date
        active.due_date = active.borrow_date + timedelta(days=14)
        db.add(Fine(student_id=student_id, borrow_id=pending_id, amount=5,
                    reason="Overdue", status="paid", paid_date=datetime.now(MANILA).date()))
        db.commit()
    # The paid fine cannot mask the overdue active loan; return remains allowed.
    assert student.post("/borrows/requests", json={"book_id": books[5]},
                        headers=headers(student)).status_code == 409
    assert staff.post(f"/borrows/{pending_id}/return", headers=headers(staff)).status_code == 200
    with Session(engine) as db:
        fines = db.scalars(select(Fine).where(Fine.borrow_id == pending_id,
                                                Fine.reason == "Overdue")).all()
        assert len(fines) == 1 and fines[0].amount == 5 and fines[0].status == "paid"
    with Session(engine) as db:
        for row in db.scalars(select(Borrow).where(
            Borrow.student_id == student_id, Borrow.status == "pending",
        )):
            row.status = "cancelled"
            row.cancelled_date = datetime.now(timezone.utc)
        db.commit()
    # Existing paid fine leaves the account eligible again.
    assert student.post("/borrows/requests", json={"book_id": books[5]},
                        headers=headers(student)).status_code == 201


@pytest.mark.db_integration
def test_late_return_creates_one_manila_fine_without_blocking_return(borrow_write_case):
    engine, staff, _, _, students, books = borrow_write_case
    issued = staff.post("/borrows/desk", json={
        "student_id": students[0][1], "book_id": books[0],
    }, headers=headers(staff)).json()["borrow_id"]
    with Session(engine) as db:
        borrow = db.get(Borrow, issued)
        borrow.borrow_date = datetime.now(MANILA) - timedelta(days=17)
        borrow.approved_date = borrow.borrow_date
        borrow.due_date = borrow.borrow_date + timedelta(days=14)
        db.commit()
    with Session(engine) as db:
        due = db.get(Borrow, issued).due_date.astimezone(MANILA).date()
    late_days = (datetime.now(MANILA).date() - due).days
    result = staff.post(f"/borrows/{issued}/return", headers=headers(staff))
    assert result.status_code == 200, result.text
    with Session(engine) as db:
        fine = db.scalar(select(Fine).where(Fine.borrow_id == issued))
        assert fine.reason == "Overdue" and fine.amount == late_days * 5
        assert fine.issued_date == datetime.now(MANILA).date()
        assert db.get(Book, books[0]).status == "Available"
    assert staff.post(f"/borrows/{issued}/return", headers=headers(staff)).status_code == 409


@pytest.mark.db_integration
def test_unpaid_fine_and_inactive_student_do_not_block_return(borrow_write_case):
    engine, staff, _, _, students, books = borrow_write_case
    issued = staff.post("/borrows/desk", json={
        "student_id": students[0][1], "book_id": books[0],
    }, headers=headers(staff)).json()["borrow_id"]
    with Session(engine) as db:
        db.add(Fine(student_id=students[0][1], borrow_id=issued,
                    amount=5, reason="Damaged", status="unpaid"))
        db.get(Account, students[0][0]).is_active = False
        db.commit()
    response = staff.post(f"/borrows/{issued}/return", headers=headers(staff))
    assert response.status_code == 200, response.text
    with Session(engine) as db:
        assert db.get(Book, books[0]).status == "Available"
        assert db.get(Borrow, issued).status == "returned"


@pytest.mark.db_integration
def test_concurrent_requests_and_book_status_are_serialized(borrow_write_case):
    engine, staff, student, _, students, books = borrow_write_case
    cookies = dict(student.cookies)

    def request(_):
        with TestClient(app, cookies=cookies) as client:
            return client.post("/borrows/requests", json={"book_id": books[0]},
                               headers=headers(client)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(request, range(2))) == [201, 409]
    with Session(engine) as db:
        assert db.scalar(select(Borrow.borrow_id).where(
            Borrow.book_id == books[0], Borrow.status == "pending",
        )) is not None
    assert staff.put(f"/books/{books[0]}", json={
        "title": "Blocked", "author": "Synthetic", "category": "Test",
        "status": "Damaged",
    }, headers=headers(staff)).status_code == 409


@pytest.mark.db_integration
def test_concurrent_approval_and_desk_issue_allow_only_one_loan(borrow_write_case):
    engine, staff, student, _, students, books = borrow_write_case
    pending = student.post("/borrows/requests", json={"book_id": books[0]},
                           headers=headers(student)).json()["borrow_id"]
    cookies = dict(staff.cookies)

    def issue(kind):
        with TestClient(app, cookies=cookies) as client:
            if kind == "approve":
                return client.post(f"/borrows/{pending}/approve",
                                   headers=headers(client)).status_code
            return client.post("/borrows/desk", json={
                "student_id": students[1][1], "book_id": books[0],
            }, headers=headers(client)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(issue, ("approve", "desk")))
    assert outcomes in ([200, 409], [201, 409])
    with Session(engine) as db:
        assert db.scalar(select(Book.status).where(Book.book_id == books[0])) == "Borrowed"
        assert len(db.scalars(select(Borrow).where(
            Borrow.book_id == books[0], Borrow.status == "active",
        )).all()) == 1
        assert db.get(Borrow, pending).status in ("active", "rejected")


@pytest.mark.db_integration
def test_failure_while_rejecting_competitor_rolls_back_loan_and_book(
    borrow_write_case, monkeypatch,
):
    engine, staff, student, peer, _, books = borrow_write_case
    first = student.post("/borrows/requests", json={"book_id": books[0]},
                         headers=headers(student)).json()["borrow_id"]
    second = peer.post("/borrows/requests", json={"book_id": books[0]},
                       headers=headers(peer)).json()["borrow_id"]
    from app.services import borrows as service
    original = service._reject_competitors

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic transaction failure")

    monkeypatch.setattr(service, "_reject_competitors", fail)
    with pytest.raises(RuntimeError, match="synthetic transaction failure"):
        staff.post(f"/borrows/{first}/approve", headers=headers(staff))
    monkeypatch.setattr(service, "_reject_competitors", original)
    with Session(engine) as db:
        assert db.get(Book, books[0]).status == "Available"
        assert [db.get(Borrow, item).status for item in (first, second)] == [
            "pending", "pending",
        ]


@pytest.mark.db_integration
def test_fine_creation_failure_rolls_back_return_and_copy(borrow_write_case, monkeypatch):
    engine, staff, _, _, students, books = borrow_write_case
    created = staff.post("/borrows/desk", json={
        "student_id": students[0][1], "book_id": books[0],
    }, headers=headers(staff))
    assert created.status_code == 201, created.text
    borrow_id = created.json()["borrow_id"]
    with Session(engine) as db:
        loan = db.get(Borrow, borrow_id)
        loan.borrow_date = datetime.now(MANILA) - timedelta(days=17)
        loan.approved_date = loan.borrow_date
        loan.due_date = loan.borrow_date + timedelta(days=14)
        db.commit()
    original = Session.scalar

    def fail_fine(self, statement, *args, **kwargs):
        if "create_fine" in str(statement):
            raise RuntimeError("synthetic fine failure")
        return original(self, statement, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Session, "scalar", fail_fine)
        with pytest.raises(RuntimeError, match="synthetic fine failure"):
            staff.post(f"/borrows/{borrow_id}/return", headers=headers(staff))
    with Session(engine) as db:
        assert db.get(Borrow, borrow_id).status == "active"
        assert db.get(Book, books[0]).status == "Borrowed"
        assert db.scalar(select(Fine.fine_id).where(Fine.borrow_id == borrow_id)) is None
