# FastAPI foundation

backend/
├── pyproject.toml                 # Fill the existing empty dependency manifest.
├── app/
│   ├── main.py                    # Fill the existing app entry point and health route.
│   ├── core/config.py             # Fill the existing environment-settings module.
│   ├── db/
│   │   ├── base.py                # Fill the existing shared SQLAlchemy model base.
│   │   └── session.py             # Fill the existing engine and request-session setup.
│   ├── models/
│   │   ├── account.py             # Fill the existing account mapping.
│   │   ├── auth_token.py          # Add the existing ERD token-table mapping.
│   │   ├── auth_session.py        # Add the reviewed session-table mapping.
│   │   ├── student.py             # Fill the existing student mapping.
│   │   ├── librarian.py           # Fill the existing librarian mapping.
│   │   ├── book.py                # Fill the existing book mapping.
│   │   ├── borrow.py              # Fill the existing borrow mapping.
│   │   └── fine.py                # Fill the existing fine mapping.
│   └── tests/test_foundation.py   # Add tests for configuration, mapping, and app startup.
└── sql/auth_session.sql           # Add the reviewed SQL definition, without running it.


# Authentication and authorization

backend/app/
├── main.py                    # Register the auth router and restrict browser origins.
├── core/
│   ├── config.py              # Validate auth secrets, cookie settings, and allowed origins.
│   └── security.py            # Implement Argon2, signed tokens, TOTP, and secret encryption.
├── api/
│   ├── deps.py                # Resolve sessions and enforce account, profile, and role checks.
│   └── routes/auth.py         # Expose authentication and account-security endpoints.
├── schemas/
│   ├── auth.py                # Validate auth requests without returning secrets.
│   └── account.py             # Define a safe current-user response.
├── services/
│   ├── accounts.py            # Coordinate registration, verification, passwords, and tokens.
│   ├── sessions.py            # Add session issuance, lookup, logout, and revocation.
│   └── email.py               # Add a replaceable email sender; external delivery needs approval.
└── tests/
    ├── test_auth.py           # Cover registration, login, MFA, reset, and session behavior.
    └── test_authorization.py  # Add ownership, role, and restricted-session tests.

backend/pyproject.toml         # Add only the approved security and test dependencies.

backend/
├── scripts/
│   └── provision_superlibrarian.py       # Add: opt-in, local-only CLI that creates the reserved staff account.
└── app/tests/
    └── test_provision_superlibrarian.py  # Add: test refusal, duplicate protection, and Argon2 hashing.