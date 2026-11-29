import pytest


def test_provisioning_rejects_nonlocal_database_urls():
    from scripts.provision_superlibrarian import require_local_url

    for url in (
        "postgresql+psycopg://admin@db.example.com/library",
        "postgresql+psycopg://admin@127.0.0.2/library",
        "postgresql+psycopg://admin@localhost.evil.com/library",
        "postgresql+psycopg://admin@localhost/library?host=remote.example",
        "postgresql+psycopg://admin@localhost/library?hostaddr=8.8.8.8",
    ):
        with pytest.raises(ValueError):
            require_local_url(url)
    require_local_url("postgresql+psycopg://admin@localhost:5432/library")
    require_local_url("postgresql+psycopg://admin@127.0.0.1/library")


def test_provisioning_requires_explicit_flag_without_invoking_script():
    import inspect
    from scripts import provision_superlibrarian

    source = inspect.getsource(provision_superlibrarian.main)
    assert 'if not args.execute:' in source
    assert 'require_local_url(settings.database_url)' in source
    assert 'with Session(engine) as db, db.begin():' in source
    assert 'librarian_id=1209021' in source
    assert 'Librarian.role == "Superlibrarian"' in source
    assert 'Superlibrarian already exists' in source
    assert 'password_hash=hash_password(password)' in source
    assert 'must_change_password=True' in source
    assert 'mfa_enabled=False' in source
