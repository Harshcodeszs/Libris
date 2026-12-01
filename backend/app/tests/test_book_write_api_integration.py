"""Guarded Libris_Test coverage of book routines, concurrency guards and history."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.main import app
from app.models.account import Account
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.models.librarian import Librarian
from app.models.student import Student
from app.tests.test_staff_auth_integration import full_login, staff_case


ORIGIN = "http://localhost:5173"


def require_book_write_routines(connection):
    rows = connection.exec_driver_sql(
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
        "p.proretset, p.prorettype = 'public.book'::regtype, "
        "p.prorettype = 'integer'::regtype "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.oid IN ("
        "to_regprocedure('public.create_book(text,text,text)'), "
        "to_regprocedure('public.update_book_details(integer,text,text,text)'), "
        "to_regprocedure('public.set_book_status(integer,character varying)'), "
        "to_regprocedure('public.soft_delete_book(integer)'))"
    ).all()
    expected = {
        "create_book": ("p_title text, p_author text, p_category text", False, False, True),
        "update_book_details": (
            "p_book_id integer, p_title text, p_author text, p_category text", False, True, False
        ),
        "set_book_status": ("p_book_id integer, p_status character varying", False, True, False),
        "soft_delete_book": ("p_book_id integer", False, True, False),
    }
    if len(rows) != 4 or any(expected.get(name) != (args, retset, book, integer)
                             for name, args, retset, book, integer in rows):
        raise RuntimeError("Libris_Test requires approved book-write routine signatures")


def test_book_write_guard_rejects_missing_signatures_without_writes():
    class Connection:
        def exec_driver_sql(self, query):
            assert query.startswith("SELECT")
            return type("Result", (), {"all": lambda self: []})()

    with pytest.raises(RuntimeError, match="book-write routine signatures"):
        require_book_write_routines(Connection())


@pytest.fixture
def write_routines(test_engine):
    with test_engine.connect() as connection:
        require_book_write_routines(connection)


@pytest.fixture
def catalog_case(write_routines, staff_case):
    engine, account_id, email, password, secret, settings = staff_case
    batch = uuid4().hex
    with Session(engine) as db:
        book = Book(title=f"Write seed {batch}", author="Writer",
                    category="Science", status="Available")
        db.add(book)
        db.flush()
        book_id = book.book_id
        db.commit()
    try:
        with TestClient(app) as client:
            full_login(client, email, password, secret)
            yield engine, client, batch, book_id
    finally:
        with engine.begin() as connection:
            ids = connection.execute(select(Book.book_id).where(
                Book.title.like(f"%{batch}%")
            )).scalars().all()
            if ids:
                connection.execute(delete(Fine).where(Fine.borrow_id.in_(
                    select(Borrow.borrow_id).where(Borrow.book_id.in_(ids))
                )))
                connection.execute(delete(Borrow).where(Borrow.book_id.in_(ids)))
                connection.execute(delete(Book).where(Book.book_id.in_(ids)))
            peers = connection.execute(select(Account.account_id).where(
                Account.email == f"write-student-{batch}@example.test"
            )).scalars().all()
            if peers:
                connection.execute(delete(Student).where(Student.account_id.in_(peers)))
                connection.execute(delete(Account).where(Account.account_id.in_(peers)))


def headers(client):
    return {"Origin": ORIGIN, "x-csrf-token": client.cookies.get("lblms_csrf")}


def details(batch, *, title="Write new", status=None):
    payload = {"title": f"{title} {batch}", "author": " Author ",
               "category": " Fiction "}
    if status is not None:
        payload["status"] = status
    return payload


@pytest.mark.db_integration
def test_create_update_delete_preserves_read_contract(catalog_case):
    engine, client, batch, _ = catalog_case
    created = client.post("/books", json=details(batch), headers=headers(client))
    assert created.status_code == 201
    book = created.json()
    assert set(book) == {"book_id", "title", "author", "category", "status", "created_at"}
    assert (book["title"], book["author"], book["category"], book["status"]) == (
        f"Write new {batch}", "Author", "Fiction", "Available"
    )
    book_id = book["book_id"]
    assert client.get(f"/books/{book_id}").status_code == 200
    updated = client.put(f"/books/{book_id}", json=details(
        batch, title="Write changed", status="Damaged"
    ), headers=headers(client))
    assert updated.status_code == 200
    assert updated.json()["status"] == "Damaged"
    assert client.get(f"/books/{book_id}").json()["title"] == f"Write changed {batch}"
    with Session(engine) as db:
        assert db.get(Book, book_id).deleted_at is None
    assert client.delete(f"/books/{book_id}", headers=headers(client)).status_code == 204
    assert client.get(f"/books/{book_id}").status_code == 404
    assert all(item["book_id"] != book_id for item in
               client.get("/books", params={"q": batch}).json()["items"])
    with Session(engine) as db:
        assert db.get(Book, book_id).deleted_at is not None
    assert client.delete(f"/books/{book_id}", headers=headers(client)).status_code == 404
    assert client.put(f"/books/{book_id}", json=details(batch),
                      headers=headers(client)).status_code == 404


@pytest.mark.db_integration
def test_duplicate_create_and_update_return_conflict_without_partial_writes(catalog_case):
    engine, client, batch, original_id = catalog_case
    duplicate = client.post("/books", json={
        "title": f"  WRITE SEED {batch}  ", "author": " writer ",
        "category": "History",
    }, headers=headers(client))
    assert duplicate.status_code == 409
    target = client.post("/books", json=details(batch), headers=headers(client))
    assert target.status_code == 201
    target_id = target.json()["book_id"]
    conflict = client.put(f"/books/{target_id}", json={
        "title": f"WRITE SEED {batch}", "author": "WRITER", "category": "History",
        "status": "Lost",
    }, headers=headers(client))
    assert conflict.status_code == 409
    with Session(engine) as db:
        assert (db.get(Book, target_id).title, db.get(Book, target_id).status) == (
            f"Write new {batch}", "Available"
        )
        assert db.get(Book, original_id).deleted_at is None


@pytest.mark.db_integration
def test_simultaneous_create_respects_unique_active_title_author(catalog_case):
    engine, client, batch, _ = catalog_case
    cookies = dict(client.cookies)

    def create(_):
        with TestClient(app, cookies=cookies) as parallel:
            return parallel.post("/books", json=details(batch, title="Write racing"),
                                 headers=headers(parallel)).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(create, range(2))) == [201, 409]
    with Session(engine) as db:
        assert len(db.scalars(select(Book).where(
            Book.title == f"Write racing {batch}", Book.deleted_at.is_(None)
        )).all()) == 1


@pytest.fixture
def borrowed_case(catalog_case, staff_case):
    engine, client, batch, book_id = catalog_case
    _, staff_account_id, *_ = staff_case
    with Session(engine) as db:
        account = Account(email=f"write-student-{batch}@example.test",
                          account_type="Student", password_hash="synthetic-hash",
                          email_verified_at=datetime.now(timezone.utc))
        db.add(account)
        db.flush()
        student = Student(account_id=account.account_id, first_name="Write", last_name="Student")
        db.add(student)
        db.flush()
        student_id = student.student_id
        db.commit()
    with Session(engine) as db:
        librarian_id = db.scalar(select(Librarian.librarian_id).where(
            Librarian.account_id == staff_account_id
        ))
    return engine, client, batch, book_id, student_id, librarian_id


@pytest.mark.db_integration
def test_pending_requests_block_status_change_and_delete_but_not_metadata(borrowed_case):
    engine, client, batch, book_id, student_id, _ = borrowed_case
    with Session(engine) as db:
        db.add(Borrow(student_id=student_id, book_id=book_id, status="pending"))
        db.commit()
    changed = client.put(f"/books/{book_id}", json=details(
        batch, title="Write pending edit", status="Damaged"
    ), headers=headers(client))
    assert changed.status_code == 409
    assert client.delete(f"/books/{book_id}", headers=headers(client)).status_code == 409
    saved = client.put(f"/books/{book_id}", json=details(
        batch, title="Write metadata", status="Available"
    ), headers=headers(client))
    assert saved.status_code == 200
    with Session(engine) as db:
        assert db.get(Book, book_id).title == f"Write metadata {batch}"
        assert db.scalar(select(Borrow).where(Borrow.book_id == book_id)).status == "pending"


@pytest.mark.db_integration
def test_book_row_lock_serializes_new_pending_request_with_status_guard(borrowed_case):
    engine, _, batch, book_id, student_id, _ = borrowed_case
    with Session(engine) as writer:
        writer.execute(select(Book.book_id).where(Book.book_id == book_id).with_for_update())
        with Session(engine) as requester:
            requester.execute(text("SET LOCAL lock_timeout = '150ms'"))
            requester.add(Borrow(student_id=student_id, book_id=book_id, status="pending"))
            with pytest.raises(OperationalError) as error:
                requester.flush()
            assert error.value.orig.sqlstate == "55P03"
            requester.rollback()
        writer.rollback()


@pytest.mark.db_integration
def test_active_loan_keeps_borrowed_metadata_edit_and_historical_references(borrowed_case):
    engine, client, batch, book_id, student_id, librarian_id = borrowed_case
    with Session(engine) as db:
        now = datetime.now(timezone.utc)
        db.get(Book, book_id).status = "Borrowed"
        borrow = Borrow(student_id=student_id, book_id=book_id, status="active",
                        processed_by_id=librarian_id, request_date=now - timedelta(days=15),
                        borrow_date=now - timedelta(days=14),
                        approved_date=now - timedelta(days=14), due_date=now + timedelta(hours=1))
        db.add(borrow)
        db.flush()
        borrow_id = borrow.borrow_id
        fine = Fine(student_id=student_id, borrow_id=borrow_id,
                    amount=1, reason="Damaged", status="unpaid")
        db.add(fine)
        db.commit()
    saved = client.put(f"/books/{book_id}", json=details(
        batch, title="Write borrowed edit"
    ), headers=headers(client))
    assert saved.status_code == 200
    assert saved.json()["status"] == "Borrowed"
    assert client.put(f"/books/{book_id}", json=details(
        batch, title="Write forbidden", status="Lost"
    ), headers=headers(client)).status_code == 409
    assert client.put(f"/books/{book_id}", json=details(
        batch, title="Write forbidden", status="Available"
    ), headers=headers(client)).status_code == 409
    assert client.delete(f"/books/{book_id}", headers=headers(client)).status_code == 409
    with Session(engine) as db:
        assert db.get(Book, book_id).title == f"Write borrowed edit {batch}"
        assert db.get(Borrow, borrow_id).book_id == book_id
        assert db.scalar(select(Fine).where(Fine.borrow_id == borrow_id)) is not None


@pytest.mark.db_integration
def test_deleted_copy_keeps_returned_borrow_and_fine_history(borrowed_case):
    engine, client, batch, book_id, student_id, _ = borrowed_case
    with Session(engine) as db:
        now = datetime.now(timezone.utc)
        borrow = Borrow(student_id=student_id, book_id=book_id, status="returned",
                        request_date=now - timedelta(days=16),
                        borrow_date=now - timedelta(days=15),
                        due_date=now - timedelta(days=1), return_date=now)
        db.add(borrow)
        db.flush()
        db.add(Fine(student_id=student_id, borrow_id=borrow.borrow_id,
                    amount=1, reason="Damaged", status="unpaid"))
        db.commit()
        borrow_id = borrow.borrow_id
    assert client.delete(f"/books/{book_id}", headers=headers(client)).status_code == 204
    with Session(engine) as db:
        assert db.get(Book, book_id).deleted_at is not None
        assert db.get(Borrow, borrow_id).book_id == book_id
        assert db.scalar(select(Fine).where(Fine.borrow_id == borrow_id)) is not None


@pytest.mark.db_integration
def test_catalog_cannot_assign_borrowed_but_can_create_off_shelf(catalog_case):
    _, client, batch, book_id = catalog_case
    assert client.put(f"/books/{book_id}", json=details(
        batch, title="Write forbidden", status="Borrowed"
    ), headers=headers(client)).status_code == 422
    response = client.post("/books", json=details(
        batch, title="Write lost", status="Lost"
    ), headers=headers(client))
    assert response.status_code == 201
    assert response.json()["status"] == "Lost"
