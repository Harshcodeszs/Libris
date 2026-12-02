"""Manual, one-time local PostgreSQL bootstrap. Never import and run automatically."""

import argparse
import getpass
import sys

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, valid_password
from app.db.session import create_db_engine
from app.models.account import Account
from app.models.librarian import Librarian


def require_local_url(value: str) -> None:
    url = make_url(value)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host not in {"localhost", "127.0.0.1", "::1"}
        or url.query
        or not url.database
    ):
        raise ValueError("Provisioning requires a local PostgreSQL connection")


def main() -> int:
    parser = argparse.ArgumentParser(description="One-time LOCAL Superlibrarian provisioning")
    parser.add_argument("--execute", action="store_true", help="Required to write any data")
    parser.add_argument("--email", required=True)
    parser.add_argument("--first-name", required=True)
    parser.add_argument("--last-name", required=True)
    args = parser.parse_args()
    if not args.execute:
        parser.error("Refusing to provision without --execute")
    settings = get_settings()
    require_local_url(settings.database_url)
    email = args.email.strip().lower()
    if not email or "@" not in email or not args.first_name.strip() or not args.last_name.strip():
        parser.error("Valid email and names are required")
    password = getpass.getpass("New temporary password: ")
    repeat = getpass.getpass("Repeat temporary password: ")
    if password != repeat or not valid_password(password):
        parser.error("Passwords must match and have 8+ characters, a letter and a number")
    engine = create_db_engine(settings)
    try:
        with Session(engine) as db, db.begin():
            db.execute(text("SELECT pg_advisory_xact_lock(1209021)"))
            existing = db.scalar(
                select(Librarian.librarian_id).where(
                    (Librarian.librarian_id == 1209021)
                    | (Librarian.role == "Superlibrarian")
                )
            )
            if existing is not None:
                raise ValueError("Superlibrarian already exists; refusing to modify it")
            if db.scalar(select(Account.account_id).where(Account.email == email)) is not None:
                raise ValueError("Account email already exists")
            account = Account(
                email=email,
                password_hash=hash_password(password),
                account_type="Staff",
                is_active=True,
                must_change_password=True,
                mfa_enabled=False,
            )
            db.add(account)
            db.flush()
            db.add(
                Librarian(
                    librarian_id=1209021,
                    account_id=account.account_id,
                    first_name=args.first_name.strip(),
                    last_name=args.last_name.strip(),
                    role="Superlibrarian",
                )
            )
    finally:
        engine.dispose()
    print("Reserved Superlibrarian provisioned; password change and MFA enrollment required.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
