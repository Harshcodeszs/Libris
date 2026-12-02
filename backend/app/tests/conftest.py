import os

import pytest
from sqlalchemy import create_engine

from app.tests.db_guard import validate_test_database_url, verify_test_database


def pytest_addoption(parser):
    parser.addoption(
        "--run-db-integration", action="store_true", default=False,
        help="Run tests that write only to the explicitly configured local Libris_Test database",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "db_integration: requires an explicit local Libris_Test connection"
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-db-integration"):
        return
    skip = pytest.mark.skip(reason="requires --run-db-integration and LBLMS_TEST_DATABASE_URL")
    for item in items:
        if "db_integration" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="module")
def test_engine():
    """Opt-in local PostgreSQL engine; reject the wrong server before test writes."""
    url = validate_test_database_url(os.environ.get("LBLMS_TEST_DATABASE_URL"))
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            verify_test_database(connection)
        yield engine
    finally:
        engine.dispose()
