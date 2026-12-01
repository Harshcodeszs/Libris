"""Guarded Libris_Test account/profile writes; never modify reserved ID 1209021."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.api.deps import Principal, current_principal
from app.core.security import token_digest, verify_password
from app.main import app
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.models.auth_token import AuthToken
from app.models.book import Book
from app.models.borrow import Borrow
from app.models.fine import Fine
from app.models.librarian import Librarian
from app.models.student import Student
from app.schemas.librarian import LibrarianUpdateIn
from app.services.librarians import update_librarian as update_staff_service
from app.tests.test_staff_auth_integration import staff_case


ORIGIN = {"Origin": "http://localhost:5173"}
PASSWORD = "TemporaryPass123"
RESET = "replacement-reset-token"


def require_librarian_write_routines(connection):
    rows = connection.exec_driver_sql(
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
        "p.proretset, p.prorettype = 'public.librarian'::regtype, "
        "p.prorettype = 'integer'::regtype "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.oid IN "
        "(to_regprocedure('public.create_librarian(integer,text,text,character varying)'), "
        "to_regprocedure('public.update_librarian_profile(integer,text,text)'), "
        "to_regprocedure('public.soft_delete_librarian(integer)'))"
    ).all()
    expected = {
        "create_librarian": (
            "p_account_id integer, p_first_name text, p_last_name text, p_role character varying",
            False, False, True,
        ),
        "update_librarian_profile": (
            "p_librarian_id integer, p_first_name text, p_last_name text", False, True, False,
        ),
        "soft_delete_librarian": ("p_librarian_id integer", False, True, False),
    }
    if len(rows) != 3 or any(expected.get(name) != (args, retset, librarian, integer)
                             for name, args, retset, librarian, integer in rows):
        raise RuntimeError("Libris_Test requires approved librarian-write routine signatures")


def test_librarian_write_guard_rejects_missing_routines_without_writes():
    class Connection:
        def exec_driver_sql(self, statement):
            assert statement.startswith("SELECT")
            return type("Result", (), {"all": lambda self: []})()

    with pytest.raises(RuntimeError, match="librarian-write routine signatures"):
        require_librarian_write_routines(Connection())


@pytest.fixture
def write_routines(test_engine):
    with test_engine.connect() as conn:
        require_librarian_write_routines(conn)


@pytest.fixture
def write_case(write_routines, staff_case):
    engine, _, staff_email, staff_password, staff_secret, settings = staff_case
    batch = uuid4().hex
    app.dependency_overrides[current_principal] = lambda: Principal(
        account=SimpleNamespace(account_type="Staff", email_verified_at=None,
                                must_change_password=False, mfa_enabled=True),
        profile=SimpleNamespace(librarian_id=1209021, role="Superlibrarian"),
        role="Superlibrarian", scope="full", session=SimpleNamespace(),
    )
    try:
        with TestClient(app) as admin:
            admin.cookies.set("lblms_csrf", "admin-test-csrf")
            yield engine, admin, batch, staff_email, staff_password, staff_secret, settings
    finally:
        with engine.begin() as conn:
            accounts = conn.execute(select(Account.account_id).where(
                Account.email.like(f"lwrite-{batch}%")
            )).scalars().all()
            if accounts:
                librarian_ids = conn.execute(select(Librarian.librarian_id).where(
                    Librarian.account_id.in_(accounts)
                )).scalars().all()
                borrow_ids = conn.execute(select(Borrow.borrow_id).where(
                    Borrow.processed_by_id.in_(librarian_ids)
                )).scalars().all()
                if borrow_ids:
                    conn.execute(delete(Fine).where(Fine.borrow_id.in_(borrow_ids)))
                    conn.execute(delete(Borrow).where(Borrow.borrow_id.in_(borrow_ids)))
                conn.execute(delete(AuthSession).where(AuthSession.account_id.in_(accounts)))
                conn.execute(delete(AuthToken).where(AuthToken.account_id.in_(accounts)))
                conn.execute(delete(Librarian).where(Librarian.account_id.in_(accounts)))
                conn.execute(delete(Account).where(Account.account_id.in_(accounts)))
            books = conn.execute(select(Book.book_id).where(
                Book.title == f"Librarian history {batch}"
            )).scalars().all()
            if books:
                conn.execute(delete(Book).where(Book.book_id.in_(books)))
            students = conn.execute(select(Account.account_id).where(
                Account.email == f"lwrite-student-{batch}@example.test"
            )).scalars().all()
            if students:
                conn.execute(delete(Student).where(Student.account_id.in_(students)))
                conn.execute(delete(Account).where(Account.account_id.in_(students)))


def admin_headers():
    return {**ORIGIN, "x-csrf-token": "admin-test-csrf"}


def profile(batch, *, suffix="primary"):
    return {
        "first_name": " Ada ", "last_name": " Lovelace ",
        "email": f"LWRITE-{batch}-{suffix}@EXAMPLE.TEST",
        "temporary_password": PASSWORD,
    }


@pytest.mark.db_integration
def test_create_requires_password_change_then_enrollment_and_mfa(write_case):
    engine, admin, batch, *_ = write_case
    created = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    assert created.status_code == 201
    body = created.json()
    assert (body["first_name"], body["last_name"], body["role"], body["email"]) == (
        "Ada", "Lovelace", "Librarian", f"lwrite-{batch}-primary@example.test"
    )
    assert body["must_change_password"] is True and body["is_active"] is True
    assert "password" not in str(body).lower().replace("must_change_password", "")
    assert "mfa_secret" not in str(body) and "account_id" not in body
    librarian_id = body["librarian_id"]
    assert librarian_id >= 1209022
    with Session(engine) as db:
        staff = db.scalar(select(Account).where(Account.email == body["email"]))
        assert verify_password(PASSWORD, staff.password_hash)
        assert (staff.mfa_enabled, staff.mfa_secret) == (False, None)
    app.dependency_overrides.pop(current_principal)
    try:
        with TestClient(app) as new_staff:
            signed_in = new_staff.post("/auth/login", json={
                "email": body["email"], "password": PASSWORD,
            }, headers=ORIGIN)
            assert signed_in.status_code == 200
            assert signed_in.json()["next_step"] == "password_change"
            assert new_staff.get("/librarians/me").status_code == 403
            changed = new_staff.post("/auth/change-password", json={
                "current_password": PASSWORD, "new_password": "PermanentPass123",
            }, headers={**ORIGIN, "x-csrf-token": new_staff.cookies.get("lblms_csrf")})
            assert changed.status_code == 200
            assert changed.json()["next_step"] == "mfa_enroll"
            enroll = new_staff.post("/auth/mfa/enroll", headers={
                **ORIGIN, "x-csrf-token": new_staff.cookies.get("lblms_csrf"),
            })
            assert enroll.status_code == 200
            from urllib.parse import parse_qs, urlparse
            secret = parse_qs(urlparse(enroll.json()["otpauth_uri"]).query)["secret"][0]
            confirm = new_staff.post("/auth/mfa/confirm", json={
                "code": pyotp.TOTP(secret).now(),
            }, headers={**ORIGIN, "x-csrf-token": new_staff.cookies.get("lblms_csrf")})
            assert confirm.status_code == 200
            assert new_staff.get("/librarians/me").json()["librarian_id"] == librarian_id
    finally:
        app.dependency_overrides[current_principal] = lambda: Principal(
            account=SimpleNamespace(account_type="Staff", email_verified_at=None,
                                    must_change_password=False, mfa_enabled=True),
            profile=SimpleNamespace(librarian_id=1209021, role="Superlibrarian"),
            role="Superlibrarian", scope="full", session=SimpleNamespace(),
        )


@pytest.mark.db_integration
def test_duplicate_email_and_reserved_id_are_safe(write_case):
    engine, admin, batch, *_ = write_case
    data = profile(batch)
    assert admin.post("/librarians", json=data, headers=admin_headers()).status_code == 201
    assert admin.post("/librarians", json={
        **data, "email": data["email"].lower(),
    }, headers=admin_headers()).status_code == 409
    assert admin.put("/librarians/1209021", json={
        "first_name": "Changed", "last_name": "Super", "email": data["email"],
    }, headers=admin_headers()).status_code == 403
    assert admin.delete("/librarians/1209021", headers=admin_headers()).status_code == 403
    with Session(engine) as db:
        assert db.scalar(select(Librarian.librarian_id).where(
            Librarian.role == "Librarian", Librarian.account_id == db.scalar(
                select(Account.account_id).where(
                    Account.email == f"lwrite-{batch}-primary@example.test"
                )
            )
        )) is not None


@pytest.mark.db_integration
def test_update_email_and_password_revokes_sessions_and_reset_tokens_but_keeps_mfa(write_case):
    engine, admin, batch, *_, settings = write_case
    response = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    assert response.status_code == 201
    created = response.json()
    librarian_id = created["librarian_id"]
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        from app.core.security import encrypt_mfa
        account.must_change_password = False
        account.mfa_secret = encrypt_mfa(pyotp.random_base32(), settings.mfa_encryption_key)
        account.mfa_enabled = True
        secret_before = account.mfa_secret
        db.add(AuthToken(
            account_id=account.account_id, token_hash=token_digest(RESET),
            token_type="password_reset", expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
        db.commit()
    app.dependency_overrides.pop(current_principal)
    try:
        with TestClient(app) as staff:
            signed = staff.post("/auth/login", json={
                "email": created["email"], "password": PASSWORD,
            }, headers=ORIGIN)
            assert signed.json()["next_step"] == "mfa_pending"
            # The stored MFA secret remains usable after the admin reset.
    finally:
        app.dependency_overrides[current_principal] = lambda: Principal(
            account=SimpleNamespace(account_type="Staff", email_verified_at=None,
                                    must_change_password=False, mfa_enabled=True),
            profile=SimpleNamespace(librarian_id=1209021, role="Superlibrarian"),
            role="Superlibrarian", scope="full", session=SimpleNamespace(),
        )
    updated = admin.put(f"/librarians/{librarian_id}", json={
        "first_name": "Grace", "last_name": "Hopper",
        "email": f"lwrite-{batch}-new@example.test",
        "temporary_password": "ReplacementPass123",
    }, headers=admin_headers())
    assert updated.status_code == 200
    assert updated.json()["email"] == f"lwrite-{batch}-new@example.test"
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == updated.json()["email"]))
        assert account.must_change_password is True
        assert account.mfa_enabled is True and account.mfa_secret == secret_before
        assert verify_password("ReplacementPass123", account.password_hash)
        assert db.scalar(select(AuthToken.token_id).where(
            AuthToken.account_id == account.account_id,
            AuthToken.token_type == "password_reset", AuthToken.used_at.is_(None),
        )) is None
        assert db.scalar(select(AuthSession.session_id).where(
            AuthSession.account_id == account.account_id, AuthSession.revoked_at.is_(None)
        )) is None
    app.dependency_overrides.pop(current_principal)
    try:
        with TestClient(app) as staff:
            assert staff.post("/auth/reset-password", json={
                "token": RESET, "new_password": "UnknownPass123",
            }, headers=ORIGIN).status_code == 400
            signed = staff.post("/auth/login", json={
                "email": updated.json()["email"], "password": "ReplacementPass123",
            }, headers=ORIGIN)
            assert signed.json()["next_step"] == "password_change"
    finally:
        app.dependency_overrides[current_principal] = lambda: Principal(
            account=SimpleNamespace(account_type="Staff", email_verified_at=None,
                                    must_change_password=False, mfa_enabled=True),
            profile=SimpleNamespace(librarian_id=1209021, role="Superlibrarian"),
            role="Superlibrarian", scope="full", session=SimpleNamespace(),
        )


@pytest.mark.db_integration
def test_deactivate_preserves_history_and_blocks_login_and_reset(write_case):
    engine, admin, batch, *_ = write_case
    response = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    assert response.status_code == 201
    created = response.json()
    librarian_id = created["librarian_id"]
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        session_id = uuid4()
        db.add(AuthSession(
            session_id=session_id, account_id=account.account_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        ))
        db.add(AuthToken(
            account_id=account.account_id, token_hash=token_digest(RESET),
            token_type="password_reset", expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
        student_account = Account(
            email=f"lwrite-student-{batch}@example.test",
            account_type="Student", password_hash="synthetic-hash",
            email_verified_at=datetime.now(timezone.utc),
        )
        db.add(student_account)
        db.flush()
        student = Student(account_id=student_account.account_id,
                          first_name="Historical", last_name="Reader")
        db.add(student)
        book = Book(title=f"Librarian history {batch}", author="Writer",
                    category="Testing")
        db.add(book)
        db.flush()
        borrow = Borrow(student_id=student.student_id, book_id=book.book_id,
                        processed_by_id=librarian_id, status="pending")
        db.add(borrow)
        db.flush()
        db.add(Fine(student_id=student.student_id, borrow_id=borrow.borrow_id,
                    reason="Damaged", amount=1, status="unpaid", settled_by=librarian_id))
        db.commit()
        borrow_id = borrow.borrow_id
    assert admin.delete(f"/librarians/{librarian_id}", headers=admin_headers()).status_code == 204
    assert admin.get(f"/librarians/{librarian_id}").status_code == 404
    assert admin.delete(f"/librarians/{librarian_id}", headers=admin_headers()).status_code == 404
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        assert account.is_active is False
        assert db.get(Librarian, librarian_id).deleted_at is not None
        assert db.get(Borrow, borrow_id).processed_by_id == librarian_id
        assert db.scalar(select(Fine).where(Fine.borrow_id == borrow_id)).settled_by == librarian_id
        assert db.scalar(select(AuthToken.token_id).where(
            AuthToken.account_id == account.account_id, AuthToken.token_type == "password_reset",
            AuthToken.used_at.is_(None),
        )) is None
        assert db.get(AuthSession, session_id).revoked_at is not None
    app.dependency_overrides.pop(current_principal)
    try:
        with TestClient(app) as staff:
            assert staff.post("/auth/login", json={
                "email": created["email"], "password": PASSWORD,
            }, headers=ORIGIN).status_code == 401
            assert staff.post("/auth/reset-password", json={
                "token": RESET, "new_password": "NewPassword123",
            }, headers=ORIGIN).status_code == 400
    finally:
        app.dependency_overrides[current_principal] = lambda: Principal(
            account=SimpleNamespace(account_type="Staff", email_verified_at=None,
                                    must_change_password=False, mfa_enabled=True),
            profile=SimpleNamespace(librarian_id=1209021, role="Superlibrarian"),
            role="Superlibrarian", scope="full", session=SimpleNamespace(),
        )


@pytest.mark.db_integration
def test_inactive_staff_cannot_redeem_a_still_valid_reset_token(write_case):
    engine, admin, batch, *_ = write_case
    response = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    assert response.status_code == 201
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == response.json()["email"]))
        account.is_active = False
        raw = f"inactive-reset-{batch}"
        db.add(AuthToken(
            account_id=account.account_id, token_hash=token_digest(raw),
            token_type="password_reset",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
        db.commit()
    app.dependency_overrides.pop(current_principal)
    try:
        with TestClient(app) as staff:
            assert staff.post("/auth/login", json={
                "email": response.json()["email"], "password": PASSWORD,
            }, headers=ORIGIN).status_code == 401
            assert staff.post("/auth/reset-password", json={
                "token": raw, "new_password": "InactiveNewPass123",
            }, headers=ORIGIN).status_code == 400
    finally:
        app.dependency_overrides[current_principal] = lambda: Principal(
            account=SimpleNamespace(account_type="Staff", email_verified_at=None,
                                    must_change_password=False, mfa_enabled=True),
            profile=SimpleNamespace(librarian_id=1209021, role="Superlibrarian"),
            role="Superlibrarian", scope="full", session=SimpleNamespace(),
        )
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == response.json()["email"]))
        assert verify_password(PASSWORD, account.password_hash)


@pytest.mark.db_integration
def test_name_only_update_keeps_sessions_and_reset_token(write_case):
    engine, admin, batch, *_ = write_case
    response = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    assert response.status_code == 201
    created = response.json()
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        now = datetime.now(timezone.utc)
        session_id = uuid4()
        db.add(AuthSession(
            session_id=session_id, account_id=account.account_id,
            expires_at=now + timedelta(minutes=30),
        ))
        db.add(AuthToken(
            account_id=account.account_id, token_hash=token_digest(RESET),
            token_type="password_reset", expires_at=now + timedelta(minutes=15),
        ))
        db.commit()
    updated = admin.put(f"/librarians/{created['librarian_id']}", json={
        "first_name": "Grace", "last_name": "Hopper", "email": created["email"],
    }, headers=admin_headers())
    assert updated.status_code == 200
    assert (updated.json()["first_name"], updated.json()["last_name"]) == ("Grace", "Hopper")
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        assert db.get(AuthSession, session_id).revoked_at is None
        assert db.scalar(select(AuthToken.token_id).where(
            AuthToken.account_id == account.account_id, AuthToken.token_hash == token_digest(RESET),
        )) is not None
        assert verify_password(PASSWORD, account.password_hash)


@pytest.mark.db_integration
def test_email_only_update_revokes_sessions_without_forcing_password_change(write_case):
    engine, admin, batch, *_ = write_case
    response = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    assert response.status_code == 201
    created = response.json()
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        account.must_change_password = False
        now = datetime.now(timezone.utc)
        session_id = uuid4()
        db.add(AuthSession(session_id=session_id, account_id=account.account_id,
                           expires_at=now + timedelta(minutes=30)))
        db.add(AuthToken(account_id=account.account_id, token_hash=token_digest(RESET),
                         token_type="password_reset", expires_at=now + timedelta(minutes=15)))
        db.commit()
    new_email = f"lwrite-{batch}-updated@example.test"
    updated = admin.put(f"/librarians/{created['librarian_id']}", json={
        "first_name": "Ada", "last_name": "Lovelace", "email": new_email,
    }, headers=admin_headers())
    assert updated.status_code == 200 and updated.json()["email"] == new_email
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == new_email))
        assert account.must_change_password is False
        assert verify_password(PASSWORD, account.password_hash)
        assert db.get(AuthSession, session_id).revoked_at is not None
        assert db.scalar(select(AuthToken.token_id).where(
            AuthToken.account_id == account.account_id, AuthToken.token_hash == token_digest(RESET),
        )) is None


@pytest.mark.db_integration
def test_update_duplicate_email_does_not_change_profile_or_sessions(write_case):
    engine, admin, batch, *_ = write_case
    first = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    second = admin.post("/librarians", json=profile(batch, suffix="other"), headers=admin_headers())
    assert first.status_code == 201 and second.status_code == 201
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == first.json()["email"]))
        session_id = uuid4()
        db.add(AuthSession(
            session_id=session_id, account_id=account.account_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        ))
        db.commit()
    response = admin.put(f"/librarians/{first.json()['librarian_id']}", json={
        "first_name": "Changed", "last_name": "Name",
        "email": second.json()["email"], "temporary_password": "ReplacementPass123",
    }, headers=admin_headers())
    assert response.status_code == 409
    with Session(engine) as db:
        assert db.get(Librarian, first.json()["librarian_id"]).first_name == "Ada"
        assert db.get(AuthSession, session_id).revoked_at is None
        account = db.scalar(select(Account).where(Account.email == first.json()["email"]))
        assert verify_password(PASSWORD, account.password_hash)


@pytest.mark.db_integration
def test_profile_routine_failure_rolls_back_account_update_and_revocation(write_case):
    engine, admin, batch, *_ = write_case
    response = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    assert response.status_code == 201
    created = response.json()
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        now = datetime.now(timezone.utc)
        session_id = uuid4()
        db.add(AuthSession(session_id=session_id, account_id=account.account_id,
                           expires_at=now + timedelta(minutes=30)))
        db.add(AuthToken(account_id=account.account_id, token_hash=token_digest(RESET),
                         token_type="password_reset", expires_at=now + timedelta(minutes=15)))
        db.commit()
    # Bypass API validation only to exercise the existing DB routine's rejection.
    invalid = LibrarianUpdateIn.model_construct(
        first_name=" ", last_name="Changed", email=f"lwrite-{batch}-new@example.test",
        temporary_password="ReplacementPass123",
    )
    with Session(engine) as db:
        with pytest.raises(Exception, match="First name is required"):
            update_staff_service(db, created["librarian_id"], invalid)
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        assert account is not None and account.must_change_password is True
        assert verify_password(PASSWORD, account.password_hash)
        assert db.get(AuthSession, session_id).revoked_at is None
        assert db.scalar(select(AuthToken.token_id).where(
            AuthToken.account_id == account.account_id, AuthToken.token_hash == token_digest(RESET),
        )) is not None
        assert db.get(Librarian, created["librarian_id"]).first_name == "Ada"


@pytest.mark.db_integration
def test_soft_delete_failure_rolls_back_account_and_session_changes(write_case):
    engine, admin, batch, *_ = write_case
    response = admin.post("/librarians", json=profile(batch), headers=admin_headers())
    assert response.status_code == 201
    created = response.json()
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        now = datetime.now(timezone.utc)
        session_id = uuid4()
        db.add(AuthSession(session_id=session_id, account_id=account.account_id,
                           expires_at=now + timedelta(minutes=30)))
        db.add(AuthToken(account_id=account.account_id, token_hash=token_digest(RESET),
                         token_type="password_reset", expires_at=now + timedelta(minutes=15)))
        db.commit()

    def break_soft_delete(connection, cursor, statement, parameters, context, executemany):
        if "soft_delete_librarian" in statement:
            raise RuntimeError("Injected soft-delete failure")

    event.listen(engine, "before_cursor_execute", break_soft_delete)
    try:
        with pytest.raises(RuntimeError, match="Injected soft-delete failure"):
            admin.delete(f"/librarians/{created['librarian_id']}", headers=admin_headers())
    finally:
        event.remove(engine, "before_cursor_execute", break_soft_delete)
    with Session(engine) as db:
        account = db.scalar(select(Account).where(Account.email == created["email"]))
        assert account.is_active is True
        assert db.get(Librarian, created["librarian_id"]).deleted_at is None
        assert db.get(AuthSession, session_id).revoked_at is None
        assert db.scalar(select(AuthToken.token_id).where(
            AuthToken.account_id == account.account_id, AuthToken.token_hash == token_digest(RESET),
        )) is not None
