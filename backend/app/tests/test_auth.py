import hashlib
from datetime import timedelta
from contextlib import nullcontext
from types import SimpleNamespace

import jwt
import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from app.main import app


def test_passwords_are_argon2_and_not_reusable_as_plaintext():
    from app.core.security import hash_password, verify_password

    encoded = hash_password("LibraryPass123")
    assert encoded.startswith("$argon2")
    assert verify_password("LibraryPass123", encoded)
    assert not verify_password("different", encoded)
    assert not verify_password("LibraryPass123", "libris$browser$hash")


def test_corrupt_argon2_hash_returns_invalid_credentials():
    from app.core.security import verify_password

    assert verify_password("secret", "$argon2id$v=19$m=1,t=1,p=1$c2FsdA$YmFk") is False


def test_single_use_token_is_random_and_only_digest_is_stored():
    from app.core.security import issue_one_time_token, token_digest

    first = issue_one_time_token()
    second = issue_one_time_token()
    assert first != second
    assert token_digest(first) == hashlib.sha256(first.encode()).hexdigest()
    assert len(token_digest(first)) == 64


def test_signed_challenge_cannot_be_used_as_a_full_session():
    from app.core.security import decode_token, issue_jwt

    secret = "a" * 48
    token = issue_jwt(1209021, "mfa_pending", secret, timedelta(minutes=5))
    assert decode_token(token, secret, "mfa_pending")["sub"] == "1209021"
    with pytest.raises(ValueError):
        decode_token(token, secret, "full")
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(token, "b" * 48, "mfa_pending")
    expired = issue_jwt(1209021, "full", secret, timedelta(seconds=-1))
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(expired, secret, "full")


def test_totp_secret_encrypted_at_rest_and_code_verified():
    from app.core.security import decrypt_mfa, encrypt_mfa, verify_totp

    key = Fernet.generate_key().decode()
    secret = pyotp.random_base32()
    cipher = encrypt_mfa(secret, key)
    assert secret not in cipher
    assert decrypt_mfa(cipher, key) == secret
    assert verify_totp(secret, pyotp.TOTP(secret).now())
    assert not verify_totp(secret, "not-a-code")


def test_browser_origin_required_for_public_auth_mutation():
    from app.core.config import AuthSettings, get_auth_settings

    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(
        jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode()
    )
    try:
        response = TestClient(app).post(
            "/auth/forgot-password", json={"email": "nobody@gmail.com"},
            headers={"Origin": "https://untrusted.example"},
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403


def test_local_email_sender_never_returns_raw_token_to_client():
    from app.services.email import LocalEmailSender

    sender = LocalEmailSender()
    sender.send_link("person@gmail.com", "email_verification", "raw-test-token")
    assert sender.messages == [("person@gmail.com", "email_verification", "raw-test-token")]


def test_registration_creates_inactive_account_and_student_before_email():
    from app.schemas.auth import RegisterIn
    from app.services.accounts import register_student
    from app.services.email import LocalEmailSender

    class Database:
        def __init__(self):
            self.added = []
            self.calls = []

        def begin(self):
            return nullcontext()

        def scalar(self, statement):
            return None

        def add(self, object_):
            self.added.append(object_)

        def flush(self):
            self.added[0].account_id = 17

        def execute(self, statement, values):
            self.calls.append((str(statement), values))
            return SimpleNamespace(scalar_one=lambda: 192021)

    db, sender = Database(), LocalEmailSender()
    register_student(
        db,
        RegisterIn(
            email="  STUDENT@GMAIL.COM ", first_name=" Ana ", last_name=" Cruz ",
            contact_number="09171234567", password="Library123",
        ),
        sender,
    )
    assert db.added[0].email == "student@gmail.com"
    assert db.added[0].is_active is False
    assert db.added[0].email_verified_at is None
    assert db.calls[0][1]["account_id"] == 17
    assert "public.create_student" in db.calls[0][0]
    assert db.added[1].token_hash == hashlib.sha256(sender.messages[0][2].encode()).hexdigest()


def test_email_verification_rejects_expired_and_used_tokens():
    from datetime import datetime, timezone
    from fastapi import HTTPException
    from app.services.accounts import verify_email
    from app.core.security import token_digest

    class Database:
        def __init__(self, used_at=None, expires_at=None):
            self.account = SimpleNamespace(account_id=17, account_type="Student", email_verified_at=None, is_active=False)
            self.token = SimpleNamespace(
                token_id=2, account_id=17, token_type="email_verification",
                token_hash=token_digest("test-token"), used_at=used_at,
                expires_at=expires_at or datetime(2020, 1, 1, tzinfo=timezone.utc),
            )

        def begin(self):
            return nullcontext()

        def scalar(self, statement):
            return self.token if "auth_token" in str(statement) else self.account

    for used in (None, datetime(2020, 1, 1, tzinfo=timezone.utc)):
        with pytest.raises(HTTPException) as error:
            verify_email(Database(used_at=used), "test-token")
        assert error.value.status_code == 400


def test_replay_after_successful_verification_is_rejected():
    from datetime import datetime, timedelta, timezone
    from fastapi import HTTPException
    from app.services.accounts import verify_email

    now = datetime.now(timezone.utc)

    class Database:
        def __init__(self):
            self.account = SimpleNamespace(account_id=17, account_type="Student", email_verified_at=None, is_active=False)
            self.token = SimpleNamespace(
                token_id=2, account_id=17, token_type="email_verification",
                used_at=None, expires_at=now + timedelta(hours=1),
            )

        def begin(self):
            return nullcontext()

        def scalar(self, statement):
            return self.token if "auth_token" in str(statement) else self.account

    db = Database()
    verify_email(db, "test-token")
    assert db.account.is_active is True
    assert db.account.email_verified_at is not None
    with pytest.raises(HTTPException) as error:
        verify_email(db, "test-token")
    assert error.value.status_code == 400


def test_auth_throttle_rejects_sixth_request_in_window():
    from fastapi import HTTPException
    from app.services.accounts import AuthThrottle

    limiter = AuthThrottle(limit=5, window_seconds=60)
    for _ in range(5):
        limiter.check("login:127.0.0.1", now=100)
    with pytest.raises(HTTPException) as error:
        limiter.check("login:127.0.0.1", now=101)
    assert error.value.status_code == 429
    limiter.check("login:127.0.0.1", now=161)


def test_login_rejects_unverified_student_before_creating_session():
    from fastapi import HTTPException
    from app.core.security import hash_password
    from app.services.accounts import login_credentials

    class Database:
        def scalar(self, statement):
            if "FROM public.account" in str(statement):
                return SimpleNamespace(account_id=17, account_type="Student", is_active=False,
                                       email_verified_at=None, password_hash=hash_password("Library123"))
            raise AssertionError("Unverified account must not query profile or create session")

    with pytest.raises(HTTPException) as error:
        login_credentials(Database(), "student@gmail.com", "Library123")
    assert error.value.status_code == 401


def test_staff_login_requires_password_change_then_mfa_before_full_access(monkeypatch):
    from app.api.routes import auth
    from app.core.config import AuthSettings, get_auth_settings
    from app.db.session import get_db

    class Database:
        def commit(self):
            pass

    account = SimpleNamespace(account_id=3, account_type="Staff",
                              must_change_password=True, mfa_enabled=False)
    scopes = []
    monkeypatch.setattr(auth, "login_credentials", lambda db, email, password: account)
    monkeypatch.setattr(auth, "issue_session", lambda db, aid, scope, settings:
                        (scopes.append(scope) or "signed-token", 300))
    app.dependency_overrides[get_db] = lambda: Database()
    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(
        jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode()
    )
    try:
        with TestClient(app) as client:
            def login():
                return client.post(
                    "/auth/login", json={"email": "staff@gmail.com", "password": "Library123"},
                    headers={"Origin": "http://localhost:5173"},
                )
            assert login().json()["next_step"] == "password_change"
            account.must_change_password = False
            assert login().json()["next_step"] == "mfa_enroll"
            account.mfa_enabled = True
            assert login().json()["next_step"] == "mfa_pending"
    finally:
        app.dependency_overrides.clear()
    assert scopes == ["password_change", "mfa_enroll", "mfa_pending"]
