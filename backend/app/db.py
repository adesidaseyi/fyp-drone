"""SQLite persistence for the backend.

Two unrelated concerns share this file (and DB), each in its own table(s):

- **Operator accounts** (`users`) — who can log into the dashboard.
- **Face-recognition watchlist + history** (`identities`, `events`) — who the
  drone looks for, and the recognition events it has logged (guide §3.2). These
  moved out of in-memory mock data in routers/rest.py so they survive a
  restart. The wire models in schemas.py double as the row shape.

One small schema, so stdlib sqlite3 directly rather than pulling in an ORM.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from app.schemas import EventRecord, GpsPoint, IdentityRecord


def _db_path() -> str:
    # Read on every call (not cached at import time) so tests can point this
    # at ":memory:" or a tmp file via monkeypatching the env var.
    return os.environ.get("GCS_DB_PATH", "gcs_users.db")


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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS identities (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                sample_count INTEGER NOT NULL,
                enrolled_at REAL NOT NULL,
                embedding TEXT
            )
            """
        )
        # Migrate DBs created before the embedding column existed.
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(identities)")}
        if "embedding" not in existing:
            conn.execute("ALTER TABLE identities ADD COLUMN embedding TEXT")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                ts REAL NOT NULL,
                identity TEXT NOT NULL,
                confidence REAL NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events (ts)")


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


# --- Face-recognition watchlist (identities) --------------------------------


def create_identity(
    identity_id: str,
    name: str,
    sample_count: int,
    enrolled_at: float,
    embedding: list[float] | None = None,
) -> IdentityRecord:
    # INSERT OR REPLACE: enrolling with an existing id overwrites it, matching
    # the previous in-memory dict-assignment semantics. The embedding (the mean
    # FaceNet vector, once real) is stored as JSON; None for reference seeds.
    embedding_json = json.dumps(embedding) if embedding is not None else None
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO identities (id, name, sample_count, enrolled_at, embedding) VALUES (?, ?, ?, ?, ?)",
            (identity_id, name, sample_count, enrolled_at, embedding_json),
        )
    return IdentityRecord(
        id=identity_id, name=name, sample_count=sample_count, enrolled_at=enrolled_at
    )


def list_enrolled_embeddings() -> list[tuple[str, list[float]]]:
    """(name, embedding) for every identity that has one — the watchlist the
    recognizer matches probes against."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT name, embedding FROM identities WHERE embedding IS NOT NULL"
        ).fetchall()
    return [(row["name"], json.loads(row["embedding"])) for row in rows]


def list_identities() -> list[IdentityRecord]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, name, sample_count, enrolled_at FROM identities ORDER BY enrolled_at"
        ).fetchall()
    return [
        IdentityRecord(
            id=row["id"],
            name=row["name"],
            sample_count=row["sample_count"],
            enrolled_at=row["enrolled_at"],
        )
        for row in rows
    ]


def delete_identity(identity_id: str) -> bool:
    """Delete an identity; returns True if a row was removed, False if absent."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM identities WHERE id = ?", (identity_id,))
    return cursor.rowcount > 0


def count_identities() -> int:
    with get_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM identities").fetchone()[0]


# --- Recognition events (history) -------------------------------------------


def append_event(
    event_id: str, ts: float, identity: str, confidence: float, lat: float, lon: float
) -> EventRecord:
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO events (id, ts, identity, confidence, lat, lon) VALUES (?, ?, ?, ?, ?, ?)",
            (event_id, ts, identity, confidence, lat, lon),
        )
    return EventRecord(
        id=event_id, ts=ts, identity=identity, confidence=confidence, gps=GpsPoint(lat=lat, lon=lon)
    )


def query_events(
    from_ts: float | None = None,
    to_ts: float | None = None,
    identity: str | None = None,
) -> list[EventRecord]:
    """Historical recognition events, newest first, with optional filters
    (guide §3.2: `/api/events?from=&to=&identity=`)."""
    clauses: list[str] = []
    params: list[object] = []
    if identity is not None:
        clauses.append("identity = ?")
        params.append(identity)
    if from_ts is not None:
        clauses.append("ts >= ?")
        params.append(from_ts)
    if to_ts is not None:
        clauses.append("ts <= ?")
        params.append(to_ts)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT id, ts, identity, confidence, lat, lon FROM events{where} ORDER BY ts DESC",
            params,
        ).fetchall()
    return [
        EventRecord(
            id=row["id"],
            ts=row["ts"],
            identity=row["identity"],
            confidence=row["confidence"],
            gps=GpsPoint(lat=row["lat"], lon=row["lon"]),
        )
        for row in rows
    ]


def count_events() -> int:
    with get_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
