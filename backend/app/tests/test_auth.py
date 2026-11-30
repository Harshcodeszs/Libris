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
        jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        allowed_origin="http://localhost:5173",
    )
    try:
        response = TestClient(app).post(
            "/auth/forgot-password", json={"email": "nobody@gmail.com"},
            headers={"Origin": "https://untrusted.example"},
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403


@pytest.fixture
def authenticated_logout_client():
    """Exercise the real HTTP guards without loading an account from PostgreSQL."""
    from app.api.deps import current_principal
    from app.core.config import AuthSettings, get_auth_settings
    from app.db.session import get_db

    session = SimpleNamespace(revoked_at=None)

    class Database:
        def __init__(self):
            self.commits = 0

        def commit(self):
            self.commits += 1

    db = Database()
    app.dependency_overrides[current_principal] = lambda: SimpleNamespace(session=session)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(
        jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        allowed_origin="http://localhost:5173",
    )
    try:
        with TestClient(app) as client:
            client.cookies.set("lblms_session", "test-session", domain="testserver.local", path="/")
            client.cookies.set("lblms_csrf", "test-csrf", domain="testserver.local", path="/")
            yield client, session, db
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("csrf_cookie", "csrf_header"),
    [
        ("test-csrf", None),
        ("test-csrf", "wrong-csrf"),
        (None, "test-csrf"),
    ],
    ids=["missing-header", "mismatched-header", "missing-cookie"],
)
def test_logout_rejects_bad_csrf_without_revoking_session(
    authenticated_logout_client, csrf_cookie, csrf_header
):
    client, session, db = authenticated_logout_client
    if csrf_cookie is None:
        client.cookies.delete("lblms_csrf")
    headers = {"Origin": "http://localhost:5173"}
    if csrf_header is not None:
        headers["X-CSRF-Token"] = csrf_header

    response = client.post("/auth/logout", headers=headers)

    assert response.status_code == 403
    assert response.json()["detail"] == "CSRF check failed"
    assert session.revoked_at is None
    assert db.commits == 0
    assert not response.headers.get_list("set-cookie")
    client.cookies.set("lblms_csrf", "test-csrf", domain="testserver.local", path="/")
    retry = client.post(
        "/auth/logout",
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": "test-csrf"},
    )
    assert retry.status_code == 200
    assert db.commits == 1


@pytest.mark.parametrize("origin", [None, "https://untrusted.example"], ids=["missing", "wrong"])
def test_logout_rejects_bad_origin_without_revoking_session(
    authenticated_logout_client, origin
):
    client, session, db = authenticated_logout_client
    headers = {"X-CSRF-Token": "test-csrf"}
    if origin is not None:
        headers["Origin"] = origin

    response = client.post("/auth/logout", headers=headers)

    assert response.status_code == 403
    assert response.json()["detail"] == "Origin not allowed"
    assert session.revoked_at is None
    assert db.commits == 0
    assert not response.headers.get_list("set-cookie")
    retry = client.post(
        "/auth/logout",
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": "test-csrf"},
    )
    assert retry.status_code == 200
    assert db.commits == 1


def test_logout_with_valid_origin_and_csrf_revokes_session_and_clears_cookies(
    authenticated_logout_client,
):
    client, session, db = authenticated_logout_client

    response = client.post(
        "/auth/logout",
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": "test-csrf"},
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Signed out"
    assert session.revoked_at is not None
    assert db.commits == 1
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 2
    for name in ("lblms_session", "lblms_csrf"):
        cookie = next(cookie for cookie in cookies if cookie.startswith(f"{name}="))
        assert "Max-Age=0" in cookie
        assert "Path=/" in cookie
        assert name not in client.cookies


@pytest.mark.parametrize("secure", [False, True], ids=["local-http", "production-https"])
def test_session_cookies_have_expected_security_attributes(secure):
    from fastapi import Response
    from app.core.config import AuthSettings
    from app.services.sessions import set_session_cookies

    settings = AuthSettings(
        jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        cookie_secure=secure,
    )
    response = Response()
    set_session_cookies(response, "signed-test-token", 300, settings)

    cookies = response.headers.getlist("set-cookie")
    assert len(cookies) == 2
    session = next(cookie for cookie in cookies if cookie.startswith("lblms_session="))
    csrf = next(cookie for cookie in cookies if cookie.startswith("lblms_csrf="))
    for cookie in cookies:
        assert "Max-Age=300" in cookie
        assert "Path=/" in cookie
        assert "SameSite=lax" in cookie
        assert ("; Secure" in cookie) is secure
    assert "; HttpOnly" in session
    assert "; HttpOnly" not in csrf
    assert csrf.split(";", 1)[0] != "lblms_csrf="


def test_local_email_sender_never_returns_raw_token_to_client():
    from app.services.email import LocalEmailSender

    sender = LocalEmailSender()
    sender.send_link("person@gmail.com", "email_verification", "raw-test-token")
    assert sender.messages == [("person@gmail.com", "email_verification", "raw-test-token")]


def test_local_email_is_the_default_without_resend_configuration(monkeypatch):
    from app.core.config import EmailSettings
    from app.services.email import LocalEmailSender, get_email_sender

    monkeypatch.delenv("EMAIL_PROVIDER", raising=False)
    settings = EmailSettings(_env_file=None)
    assert isinstance(get_email_sender(settings), LocalEmailSender)


@pytest.mark.parametrize("values", [
    {"email_provider": "resend"},
    {"email_provider": "resend", "resend_api_key": "re_test"},
    {"email_provider": "resend", "resend_api_key": "re_test", "email_from": "Library <noreply@example.com>"},
    {
        "email_provider": "resend", "resend_api_key": "re_test",
        "email_from": "noreply@example.com", "email_link_base_url": "http://example.com",
    },
    {
        "email_provider": "resend", "resend_api_key": "re_test",
        "email_from": "noreply@example.com", "email_link_base_url": "https://example.com/?next=evil",
    },
    {
        "email_provider": "resend", "resend_api_key": "re_test",
        "email_from": "not-an-address", "email_link_base_url": "https://example.com",
    },
    {
        "email_provider": "resend", "resend_api_key": "re_test",
        "email_from": "noreply@example.com", "email_link_base_url": "https://user@example.com",
    },
    {
        "email_provider": "resend", "resend_api_key": "re_test",
        "email_from": "noreply@example.com", "email_link_base_url": "https://example.com/path",
    },
    {"email_provider": "unknown"},
])
def test_resend_configuration_rejects_incomplete_or_unsafe_values(values):
    from app.core.config import EmailSettings

    with pytest.raises(ValueError) as error:
        EmailSettings(_env_file=None, **values)
    assert "re_test" not in str(error.value)


@pytest.mark.parametrize("purpose,expected_subject,expected_url", [
    ("email_verification", "Verify your email", "https://library.example/verify-email?token=raw%2Btoken%2F%3F"),
    ("password_reset", "Reset your password", "https://library.example/reset-password?token=raw%2Btoken%2F%3F"),
])
def test_resend_sends_private_token_only_in_expected_https_link(
    monkeypatch, purpose, expected_subject, expected_url
):
    import json
    from app.core.config import EmailSettings
    from app.services import email as delivery

    requests = []

    def fake_open(request, timeout):
        requests.append((request, timeout))
        return nullcontext(SimpleNamespace(status=200))

    monkeypatch.setattr(delivery, "build_opener", lambda *args: SimpleNamespace(open=fake_open))
    settings = EmailSettings(
        email_provider="resend", resend_api_key="re_private_test",
        email_from="Library <noreply@example.com>",
        email_link_base_url="https://library.example", _env_file=None,
    )
    sender = delivery.get_email_sender(settings)
    sender.send_link("person@gmail.com", purpose, "raw+token/?")
    request, timeout = requests[0]
    payload = json.loads(request.data)
    assert request.full_url == "https://api.resend.com/emails"
    assert request.get_header("Authorization") == "Bearer re_private_test"
    assert payload["from"] == "Library <noreply@example.com>"
    assert payload["to"] == ["person@gmail.com"]
    assert payload["subject"] == expected_subject
    assert expected_url in payload["text"]
    assert timeout <= 10
    assert len(requests) == 1
    assert "re_private_test" not in repr(sender)


@pytest.mark.parametrize("failure", ["quota", "network"])
def test_resend_failure_is_sanitized_and_does_not_fall_back_to_local(monkeypatch, failure):
    from urllib.error import HTTPError, URLError
    from app.core.config import EmailSettings
    from app.services import email as delivery

    def failed_open(request, timeout):
        if failure == "quota":
            raise HTTPError(request.full_url, 429, "raw-token secret", {}, None)
        raise URLError("raw-token secret")

    monkeypatch.setattr(delivery, "build_opener", lambda *args: SimpleNamespace(open=failed_open))
    sender = delivery.get_email_sender(EmailSettings(
        email_provider="resend", resend_api_key="re_private_test",
        email_from="noreply@example.com", email_link_base_url="https://library.example",
        _env_file=None,
    ))
    with pytest.raises(delivery.EmailDeliveryError) as error:
        sender.send_link("person@gmail.com", "password_reset", "raw-token")
    assert "raw-token" not in str(error.value)
    assert "re_private_test" not in str(error.value)
    assert error.value.__cause__ is None
    assert not isinstance(sender, delivery.LocalEmailSender)


def test_resend_rejects_unexpected_non_success_response(monkeypatch):
    from app.core.config import EmailSettings
    from app.services import email as delivery

    monkeypatch.setattr(delivery, "build_opener", lambda *args: SimpleNamespace(
        open=lambda request, timeout: nullcontext(SimpleNamespace(status=302))
    ))
    sender = delivery.get_email_sender(EmailSettings(
        email_provider="resend", resend_api_key="re_private_test",
        email_from="noreply@example.com", email_link_base_url="https://library.example",
        _env_file=None,
    ))
    with pytest.raises(delivery.EmailDeliveryError):
        sender.send_link("student@gmail.com", "email_verification", "raw-token")


def test_resend_does_not_forward_authorization_on_redirect(monkeypatch):
    from app.core.config import EmailSettings
    from app.services import email as delivery

    handlers = []

    def fake_opener(*args):
        handlers.extend(args)
        return SimpleNamespace(open=lambda request, timeout: nullcontext(SimpleNamespace(status=302)))

    monkeypatch.setattr(delivery, "build_opener", fake_opener, raising=False)
    sender = delivery.get_email_sender(EmailSettings(
        email_provider="resend", resend_api_key="re_private_test",
        email_from="noreply@example.com", email_link_base_url="https://library.example",
        _env_file=None,
    ))
    with pytest.raises(delivery.EmailDeliveryError):
        sender.send_link("student@gmail.com", "email_verification", "raw-token")
    assert len(handlers) == 1
    assert handlers[0].redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example") is None


@pytest.fixture
def delivery_client(monkeypatch):
    from app.api.routes import auth
    from app.core.config import AuthSettings, get_auth_settings
    from app.db.session import get_db
    from app.services.accounts import AuthThrottle
    from app.services.email import EmailDeliveryError, get_email_sender

    class Database:
        def __init__(self):
            self.account = None
            self.tokens = []
            self.deliver = False

        def begin(self):
            return nullcontext()

        def scalar(self, statement):
            return self.account if self.deliver else None

        def add(self, item):
            if hasattr(item, "email"):
                self.account = item
            else:
                self.tokens.append(item)

        def flush(self):
            self.account.account_id = 17

        def execute(self, statement, values=None):
            return SimpleNamespace(scalar_one=lambda: 99)

    class Sender:
        def __init__(self):
            self.fail = True
            self.sent = []

        def send_link(self, email, purpose, raw_token):
            if self.fail:
                raise EmailDeliveryError("Email delivery unavailable")
            self.sent.append((email, purpose, raw_token))

    db, sender = Database(), Sender()
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_email_sender] = lambda: sender
    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(
        jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        allowed_origin="http://localhost:5173", _env_file=None,
    )
    monkeypatch.setattr(auth, "auth_throttle", AuthThrottle())
    try:
        with TestClient(app) as client:
            yield db, sender, client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def test_failed_registration_delivery_can_recover_with_resend(delivery_client):
    db, sender, client = delivery_client
    origin = {"Origin": "http://localhost:5173"}
    response = client.post("/auth/register", headers=origin, json={
        "email": "student@gmail.com", "first_name": "Ana", "last_name": "Cruz",
        "contact_number": "09171234567", "password": "Library123",
    })
    assert response.status_code == 503
    assert "retry" in response.text.lower()
    assert db.account is not None and db.account.is_active is False
    assert len(db.tokens) == 1
    assert db.tokens[0].token_hash not in response.text
    sender.fail = False
    db.deliver = True
    resend = client.post(
        "/auth/resend-verification", headers=origin, json={"email": "student@gmail.com"},
    )
    assert resend.status_code == 202
    assert len(sender.sent) == 1
    assert sender.sent[0][:2] == ("student@gmail.com", "email_verification")
    assert sender.sent[0][2] not in resend.text


@pytest.mark.parametrize("path,eligible", [
    ("/auth/resend-verification", True),
    ("/auth/forgot-password", True),
    ("/auth/resend-verification", False),
    ("/auth/forgot-password", False),
])
def test_delivery_failures_and_missing_accounts_return_same_generic_response(
    delivery_client, path, eligible
):
    db, sender, client = delivery_client
    db.account = SimpleNamespace(
        account_id=17, email="student@gmail.com", account_type="Student",
        email_verified_at=None, is_active=True,
    )
    db.deliver = eligible
    origin = {"Origin": "http://localhost:5173"}
    response = client.post(path, json={"email": "student@gmail.com"}, headers=origin)
    assert response.status_code == 202
    assert response.json() == {
        "message": (
            "If eligible, a verification link has been sent" if path.endswith("resend-verification")
            else "If eligible, a reset link has been sent"
        )
    }
    assert sender.sent == []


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
        jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode(),
        allowed_origin="http://localhost:5173",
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


@pytest.mark.parametrize(
    ("scope", "expected_seconds"),
    [
        ("password_change", 600),
        ("mfa_enroll", 600),
        ("mfa_pending", 300),
        ("full", 28800),
    ],
)
def test_issued_session_lifetime_matches_scope_and_sets_initial_activity(scope, expected_seconds):
    from app.core.config import AuthSettings
    from app.services.sessions import issue_session, set_session_cookies
    from fastapi import Response

    class Database:
        def add(self, session):
            self.session = session

        def flush(self):
            pass

    db = Database()
    settings = AuthSettings(jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode())
    token, age = issue_session(db, 17, scope, settings)
    payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])

    assert age == expected_seconds
    assert payload["exp"] - payload["iat"] == expected_seconds
    assert db.session.expires_at - db.session.created_at == timedelta(seconds=expected_seconds)
    assert db.session.last_activity_at == db.session.created_at
    response = Response()
    set_session_cookies(response, token, age, settings)
    assert all(f"Max-Age={expected_seconds}" in cookie for cookie in response.headers.getlist("set-cookie"))


def test_concurrent_logins_keep_independent_session_ids():
    from app.core.config import AuthSettings
    from app.services.sessions import issue_session

    class Database:
        def __init__(self):
            self.sessions = []

        def add(self, session):
            self.sessions.append(session)

        def flush(self):
            pass

    db = Database()
    settings = AuthSettings(jwt_secret="a" * 48, mfa_encryption_key=Fernet.generate_key().decode())
    first, _ = issue_session(db, 17, "full", settings)
    second, _ = issue_session(db, 17, "full", settings)
    assert first != second
    assert db.sessions[0].session_id != db.sessions[1].session_id
    assert all(session.account_id == 17 and session.revoked_at is None for session in db.sessions)
