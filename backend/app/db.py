"""Minimal SQLite persistence for operator accounts (the `users` table).

Separate from the face-recognition watchlist (`IdentityRecord` in schemas.py,
still in-memory mock data in routers/rest.py) — this is a different concern:
who can log into the dashboard, not who the drone is looking for. One table,
so stdlib sqlite3 directly rather than pulling in an ORM.
"""

from __future__ import annotations

import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass


def _db_path() -> str:
    # Read on every call (not cached at import time) so tests can point this
    # at ":memory:" or a tmp file via monkeypatching the env var.
    #
    # `or`, not `.get(key, default)`: an unfilled-in .env line (`GCS_DB_PATH=`,
    # present but empty) must fall back to the default too, not just a fully
    # absent variable. Learned the hard way — sqlite3.connect("") silently
    # opens a private temporary database that's discarded when the
    # connection closes, so every query looked like "no such table: users"
    # even though the real database on disk was untouched and fine.
    return os.environ.get("GCS_DB_PATH") or "gcs_users.db"


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(_db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )


@dataclass
class UserRecord:
    id: str
    username: str
    password_hash: str
    role: str
    created_at: float


def create_user(username: str, password_hash: str, role: str) -> UserRecord:
    user_id = str(uuid.uuid4())
    created_at = time.time()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO users (id, username, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, username, password_hash, role, created_at),
        )
    return UserRecord(user_id, username, password_hash, role, created_at)


def get_user_by_username(username: str) -> UserRecord | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if row is None:
        return None
    return UserRecord(row["id"], row["username"], row["password_hash"], row["role"], row["created_at"])


def list_usernames_by_role(role: str) -> list[str]:
    with get_connection() as conn:
        rows = conn.execute("SELECT username FROM users WHERE role = ?", (role,)).fetchall()
    return [row["username"] for row in rows]


def delete_user(username: str) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM users WHERE username = ?", (username,))
