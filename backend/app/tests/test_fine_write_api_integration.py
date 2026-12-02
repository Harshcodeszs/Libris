"""Guarded local Libris_Test coverage of Fine writes and Borrowing coordination."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.main import app
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.tests.test_borrow_write_api_integration import (
    borrow_write_case, borrowing_routines, headers,
)
from app.tests.test_staff_auth_integration import staff_case


MANILA = ZoneInfo("Asia/Manila")


def require_fine_write_routines(connection):
    signatures = (
        "public.create_fine(integer,integer,numeric,character varying)",
        "public.pay_fine(integer,integer,date)",
        "public.waive_fine(integer,integer,date)",
    )
    rows = [
        connection.exec_driver_sql(
            "SELECT p.prorettype::regtype::text FROM pg_proc AS p "
            "WHERE p.oid = to_regprocedure(%s)",
            (signature,),
        ).scalar_one_or_none() for signature in signatures
    ]
    if rows != ["integer", "fine", "fine"]:
        raise RuntimeError("Libris_Test requires approved Fine write routine signatures")


def test_fine_write_guard_rejects_missing_signatures():
    class Connection:
        def exec_driver_sql(self, statement, params):
            assert statement.startswith("SELECT")
            return type("Rows", (), {"scalar_one_or_none": lambda self: None})()
    with pytest.raises(RuntimeError, match="Fine write routine signatures"):
        require_fine_write_routines(Connection())


@pytest.fixture
def fine_write_routines(test_engine):
    with test_engine.connect() as connection:
        require_fine_write_routines(connection)


@pytest.fixture
def fine_case(fine_write_routines, borrow_write_case):
    # This guard runs before borrow_write_case creates synthetic Staff/Student rows.
    try:
        yield borrow_write_case
    finally:
        engine, _, _, _, students, _ = borrow_write_case
        with engine.begin() as connection:
            connection.execute(delete(Fine).where(
                Fine.student_id.in_([student_id for _, student_id, _ in students]),
            ))


def issue(staff, student_id, reason, *, amount="12.50", borrow_id=None):
    body = {"student_id": student_id, "reason": reason, "amount": amount}
    if borrow_id is not None:
        body["borrow_id"] = borrow_id
    return staff.post("/fines", json=body, headers=headers(staff))


@pytest.mark.db_integration
def test_manual_fine_issue_pay_waive_preserve_history_and_reads(fine_case):
    engine, staff, student, _, students, books = fine_case
    student_id = students[0][1]
    damaged = issue(staff, student_id, "Damaged")
    assert damaged.status_code == 201, damaged.text
    data = damaged.json()
    assert data["borrow_id"] is None and data["amount"] == "12.50"
    assert data["status"] == "unpaid" and data["settled_by"] is None
    assert data["issued_date"] == datetime.now(MANILA).date().isoformat()
    assert student.get("/fines/mine").json()["recorded_totals"]["unpaid"] == "12.50"
    paid = staff.post(f"/fines/{data['fine_id']}/pay", headers=headers(staff))
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "paid"
    assert paid.json()["settled_by"] == paid.json()["settled_by_librarian"]["librarian_id"]
    assert paid.json()["paid_date"] == datetime.now(MANILA).date().isoformat()
    assert paid.json()["waived_date"] is None
    assert staff.post(f"/fines/{data['fine_id']}/waive",
                      headers=headers(staff)).status_code == 409
    lost = issue(staff, student_id, "Lost", amount="1.00")
    assert lost.status_code == 201, lost.text
    waived = staff.post(f"/fines/{lost.json()['fine_id']}/waive",
                        headers=headers(staff))
    assert waived.status_code == 200, waived.text
    assert waived.json()["status"] == "waived"
    assert waived.json()["waived_date"] == datetime.now(MANILA).date().isoformat()
    assert waived.json()["paid_date"] is None
    assert student.get(f"/fines/{data['fine_id']}").json()["status"] == "paid"
    with Session(engine) as db:
        assert db.get(Fine, data["fine_id"]).amount == Decimal("12.50")


@pytest.mark.db_integration
def test_lost_restrictions_and_linked_ownership_do_not_change_copy(fine_case):
    engine, staff, _, _, students, books = fine_case
    own, peer = students[0][1], students[1][1]
    active = staff.post("/borrows/desk", json={
        "student_id": own, "book_id": books[0],
    }, headers=headers(staff)).json()["borrow_id"]
    assert issue(staff, own, "Lost", borrow_id=active).status_code == 409
    assert issue(staff, own, "Lost").status_code == 409
    assert issue(staff, peer, "Damaged", borrow_id=active).status_code == 409
    damaged = issue(staff, own, "Damaged", borrow_id=active)
    assert damaged.status_code == 201, damaged.text
    with Session(engine) as db:
        assert db.get(Book, books[0]).status == "Borrowed"
        assert db.get(Borrow, active).status == "active"
    assert staff.post(f"/borrows/{active}/return", headers=headers(staff)).status_code == 200
    lost = issue(staff, own, "Lost", borrow_id=active)
    assert lost.status_code == 201, lost.text
    with Session(engine) as db:
        assert db.get(Book, books[0]).status == "Available"
        assert db.get(Borrow, active).status == "returned"


@pytest.mark.db_integration
def test_unpaid_fines_block_new_loan_but_not_return(fine_case):
    _, staff, student, _, students, books = fine_case
    student_id = students[0][1]
    active = staff.post("/borrows/desk", json={
        "student_id": student_id, "book_id": books[0],
    }, headers=headers(staff)).json()["borrow_id"]
    assert issue(staff, student_id, "Damaged", borrow_id=active).status_code == 201
    assert student.post("/borrows/requests", json={"book_id": books[1]},
                        headers=headers(student)).status_code == 409
    assert staff.post(f"/borrows/{active}/return", headers=headers(staff)).status_code == 200


@pytest.mark.db_integration
def test_legacy_active_overdue_fine_cannot_be_settled_until_return(fine_case):
    engine, staff, _, _, students, books = fine_case
    student_id = students[0][1]
    active = staff.post("/borrows/desk", json={
        "student_id": student_id, "book_id": books[0],
    }, headers=headers(staff)).json()["borrow_id"]
    with Session(engine) as db:
        loan = db.get(Borrow, active)
        loan.borrow_date = datetime.now(timezone.utc) - timedelta(days=17)
        loan.approved_date = loan.borrow_date
        loan.due_date = loan.borrow_date + timedelta(days=14)
        fine = Fine(student_id=student_id, borrow_id=active, amount=5,
                    reason="Overdue", status="unpaid")
        db.add(fine)
        db.flush()
        fine_id = fine.fine_id
        db.commit()
    for operation in ("pay", "waive"):
        assert staff.post(f"/fines/{fine_id}/{operation}",
                          headers=headers(staff)).status_code == 409
    assert staff.post(f"/borrows/{active}/return", headers=headers(staff)).status_code == 200
    with Session(engine) as db:
        assert db.get(Fine, fine_id).amount == 5
        assert len(db.scalars(select(Fine).where(
            Fine.borrow_id == active, Fine.reason == "Overdue",
        )).all()) == 1
    assert staff.post(f"/fines/{fine_id}/pay", headers=headers(staff)).status_code == 200


@pytest.mark.db_integration
def test_concurrent_pay_waive_settles_once(fine_case):
    engine, staff, _, _, students, _ = fine_case
    fine_id = issue(staff, students[0][1], "Damaged").json()["fine_id"]
    cookies = dict(staff.cookies)

    def settle(operation):
        with TestClient(app, cookies=cookies) as client:
            return client.post(f"/fines/{fine_id}/{operation}",
                               headers=headers(client)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(settle, ("pay", "waive"))) == [200, 409]
    with Session(engine) as db:
        row = db.get(Fine, fine_id)
        assert row.status in ("paid", "waived")
        assert (row.paid_date is None) != (row.waived_date is None)


@pytest.mark.db_integration
def test_concurrent_manual_fine_and_borrow_request_serialize(fine_case):
    engine, staff, student, _, students, books = fine_case
    staff_cookies = dict(staff.cookies)
    student_cookies = dict(student.cookies)

    def write(kind):
        if kind == "fine":
            with TestClient(app, cookies=staff_cookies) as client:
                return issue(client, students[0][1], "Damaged").status_code
        with TestClient(app, cookies=student_cookies) as client:
            return client.post("/borrows/requests", json={"book_id": books[0]},
                               headers=headers(client)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        fine_status, request_status = pool.map(write, ("fine", "request"))
    assert fine_status == 201 and request_status in (201, 409)
    with Session(engine) as db:
        assert db.scalar(select(Fine.fine_id).where(
            Fine.student_id == students[0][1], Fine.status == "unpaid",
        )) is not None
        if request_status == 409:
            assert db.scalar(select(Borrow.borrow_id).where(
                Borrow.student_id == students[0][1], Borrow.book_id == books[0],
            )) is None


@pytest.mark.db_integration
def test_issue_failure_rolls_back_record(fine_case, monkeypatch):
    engine, staff, _, _, students, _ = fine_case
    from app.services import fines as service
    original = Session.execute

    def fail_after_issue_date(self, statement, *args, **kwargs):
        result = original(self, statement, *args, **kwargs)
        if "UPDATE public.fine" in str(statement) and "issued_date" in str(statement):
            raise RuntimeError("synthetic issue failure")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(Session, "execute", fail_after_issue_date)
        with pytest.raises(RuntimeError, match="synthetic issue failure"):
            issue(staff, students[0][1], "Damaged", amount="31.77")
    with Session(engine) as db:
        assert db.scalar(select(Fine.fine_id).where(
            Fine.student_id == students[0][1], Fine.amount == Decimal("31.77"),
        )) is None


@pytest.mark.db_integration
def test_settlement_failure_rolls_back_status_and_staff_attribution(fine_case, monkeypatch):
    engine, staff, _, _, students, _ = fine_case
    fine_id = issue(staff, students[0][1], "Damaged").json()["fine_id"]
    original = Session.execute

    def fail_after_pay(self, statement, *args, **kwargs):
        result = original(self, statement, *args, **kwargs)
        if "pay_fine" in str(statement):
            raise RuntimeError("synthetic settlement failure")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(Session, "execute", fail_after_pay)
        with pytest.raises(RuntimeError, match="synthetic settlement failure"):
            staff.post(f"/fines/{fine_id}/pay", headers=headers(staff))
    with Session(engine) as db:
        fine = db.get(Fine, fine_id)
        assert fine.status == "unpaid"
        assert fine.settled_by is None and fine.paid_date is None
