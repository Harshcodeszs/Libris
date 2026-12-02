"""Guarded Books Read API tests; only synthetic copies are written to Libris_Test."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.main import app
from app.models.book import Book
from app.tests.test_staff_auth_integration import full_login, staff_case
from app.tests.test_student_auth_integration import ORIGIN, PASSWORD, register, student_case


def require_book_read_routines(connection):
    rows = connection.exec_driver_sql(
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
        "p.proretset, p.prorettype = 'public.book'::regtype "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.oid IN "
        "(to_regprocedure('public.get_book(integer)'), to_regprocedure('public.get_books()'))"
    ).all()
    expected = {
        "get_book": ("p_book_id integer", True, True),
        "get_books": ("", True, True),
    }
    if len(rows) != 2 or any(expected.get(name) != (args, retset, retbook)
                             for name, args, retset, retbook in rows):
        raise RuntimeError("Libris_Test requires the approved book-read routine signatures")


def test_book_routine_guard_rejects_missing_functions_without_writes():
    class Connection:
        def exec_driver_sql(self, sql):
            assert sql.startswith("SELECT")
            return type("Result", (), {"all": lambda self: []})()

    with pytest.raises(RuntimeError, match="book-read routine signatures"):
        require_book_read_routines(Connection())


@pytest.fixture
def books_case(test_engine):
    with test_engine.connect() as connection:
        require_book_read_routines(connection)
    batch = uuid4().hex
    with Session(test_engine) as db:
        books = [
            Book(title=f"Alpha {batch}", author="Test Reader", category="Science", status="Available"),
            Book(title=f"Zeta {batch}", author="Test Reader", category="Science", status="Borrowed"),
            Book(title=f"Beta {batch}", author="Test Reader", category="History", status="Damaged"),
            Book(
                title=f"Hidden {batch}", author="Test Reader", category="Science",
                status="Available", deleted_at=datetime.now(timezone.utc),
            ),
        ]
        db.add_all(books)
        db.flush()
        ids = [item.book_id for item in books]
        db.commit()
    try:
        yield test_engine, batch, ids
    finally:
        with test_engine.begin() as connection:
            connection.execute(delete(Book).where(Book.book_id.in_(ids)))


@pytest.mark.db_integration
def test_student_can_filter_page_and_sort_visible_books(student_case, books_case):
    _, client, email, sender = student_case
    _, batch, ids = books_case
    assert register(client, email).status_code == 202
    assert client.post(
        "/auth/verify-email", json={"token": sender.messages[-1][2]}, headers=ORIGIN
    ).status_code == 200
    assert client.post(
        "/auth/login", json={"email": email, "password": PASSWORD}, headers=ORIGIN
    ).status_code == 200

    response = client.get("/books", params={"q": batch, "limit": 1, "offset": 1})
    assert response.status_code == 200
    result = response.json()
    assert (result["total"], result["limit"], result["offset"]) == (3, 1, 1)
    assert [item["book_id"] for item in result["items"]] == [ids[2]]
    assert set(result["items"][0]) == {
        "book_id", "title", "author", "category", "status", "created_at"
    }

    science = client.get("/books", params={"q": batch, "category": "Science"}).json()
    assert science["total"] == 2
    assert [item["book_id"] for item in science["items"]] == [ids[0], ids[1]]
    available = client.get("/books", params={"q": batch, "status": "Available"}).json()
    assert [item["book_id"] for item in available["items"]] == [ids[0]]
    assert client.get("/books", params={"q": batch + "%"}).json()["total"] == 0


@pytest.mark.db_integration
def test_staff_book_detail_excludes_deleted_and_unknown_copies(staff_case, books_case):
    _, _, email, password, secret, _ = staff_case
    _, batch, ids = books_case
    with TestClient(app) as client:
        full_login(client, email, password, secret)
        found = client.get(f"/books/{ids[0]}")
        assert found.status_code == 200
        assert found.json()["title"] == f"Alpha {batch}"
        assert set(found.json()) == {
            "book_id", "title", "author", "category", "status", "created_at"
        }
        assert client.get(f"/books/{ids[3]}").status_code == 404
        assert client.get("/books/2147483647").status_code == 404
