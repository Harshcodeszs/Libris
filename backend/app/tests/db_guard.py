"""Read-only checks shared by integration tests before any test data is written."""

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def validate_test_database_url(raw):
    """Reject unsafe connection targets before constructing a database engine."""
    if not raw:
        raise ValueError("Set LBLMS_TEST_DATABASE_URL for local Libris_Test")
    try:
        url = make_url(raw)
        if (
            url.drivername != "postgresql+psycopg"
            or url.host != "127.0.0.1"
            or url.database != "Libris_Test"
            or not url.username
            or url.query
        ):
            raise ValueError
        return url
    except (ArgumentError, TypeError, ValueError):
        raise ValueError("Only an explicit local Libris_Test URL is allowed") from None


def verify_test_database(connection):
    """Check actual server identity and installed schema before any write."""
    identity = connection.exec_driver_sql(
        "SELECT current_database(), host(inet_server_addr()), current_schema()"
    ).one()
    if tuple(identity) != ("Libris_Test", "127.0.0.1", "public"):
        raise RuntimeError("Connection is not the local public Libris_Test database")
    tables = set(connection.exec_driver_sql(
        "SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = 'public'"
    ).scalars())
    required = {
        "account", "auth_token", "auth_session", "student",
        "librarian", "book", "borrow", "fine",
    }
    if not required.issubset(tables):
        raise RuntimeError("Libris_Test schema is incomplete")
    columns = set(connection.exec_driver_sql(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = 'auth_session'"
    ).scalars())
    if not {
        "session_id", "account_id", "created_at",
        "last_activity_at", "expires_at", "revoked_at",
    }.issubset(columns):
        raise RuntimeError("Libris_Test auth_session columns are incomplete")
