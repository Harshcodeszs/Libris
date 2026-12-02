import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return _hasher.verify(encoded, password)
    except (InvalidHashError, VerificationError):
        return False


def valid_password(password: str) -> bool:
    return len(password) >= 8 and bool(re.search("[A-Za-z]", password)) and bool(re.search(r"\d", password))


def issue_one_time_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_jwt(
    account_id: int, scope: str, secret: str, lifetime: timedelta, session_id: str | None = None
) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(account_id),
            "scope": scope,
            "jti": session_id or str(uuid4()),
            "iat": now,
            "exp": now + lifetime,
        },
        secret,
        algorithm="HS256",
    )


def decode_token(token: str, secret: str, scope: str) -> dict:
    payload = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        options={"require": ["sub", "scope", "jti", "iat", "exp"]},
    )
    if payload["scope"] != scope:
        raise ValueError("Incorrect authentication scope")
    return payload


def encrypt_mfa(value: str, key: str) -> str:
    return Fernet(key.encode()).encrypt(value.encode()).decode()


def decrypt_mfa(value: str, key: str) -> str:
    return Fernet(key.encode()).decrypt(value.encode()).decode()


def verify_totp(secret: str, code: str) -> bool:
    return bool(re.fullmatch(r"\d{6}", code)) and pyotp.TOTP(secret).verify(code, valid_window=1)
