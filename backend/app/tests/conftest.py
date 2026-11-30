import pytest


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
