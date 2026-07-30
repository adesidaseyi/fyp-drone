import os

# Must be set before any test module imports app.main (which transitively
# imports app.auth, which reads this at import time and fails fast if unset).
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-but-long-enough")

import pytest


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Point every test at its own fresh SQLite file so tests can't see
    each other's users (sqlite3 :memory: can't be used here since app.db
    opens a new connection per call, and :memory: doesn't persist across
    connections)."""
    monkeypatch.setenv("GCS_DB_PATH", str(tmp_path / "test.db"))
    from app.db import init_db

    init_db()
