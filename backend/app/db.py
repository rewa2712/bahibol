"""SQLite access. One file, created on first use. No external database."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    type TEXT NOT NULL CHECK (type IN ('credit', 'payment')),
    amount INTEGER NOT NULL CHECK (amount > 0),
    items_json TEXT NOT NULL DEFAULT '[]',
    raw_text TEXT,
    created_at TEXT NOT NULL,
    created_on TEXT NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0 CHECK (undone IN (0, 1))
);

CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    message TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'sent', 'cancelled')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    text TEXT NOT NULL,
    speak_text TEXT,
    kind TEXT,
    payload TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_entries_customer ON entries(customer_id, undone);
CREATE INDEX IF NOT EXISTS idx_entries_day ON entries(created_on, type, undone);
"""


def db_path() -> Path:
    raw = os.environ.get("BAHIBOL_DB", "data/bahibol.db")
    path = Path(raw)
    if not path.is_absolute():
        # Resolve relative paths from the repository root when running locally,
        # and from /app when running in the container (WORKDIR).
        root = Path(__file__).resolve().parents[2]
        path = root / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
    if os.environ.get("BAHIBOL_SEED", "1") != "0":
        # Imported lazily so tests can init an empty file before seed helpers load.
        from app.seed import seed_if_empty

        seed_if_empty()


def query_all(sql: str, params: tuple = ()) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def query_one(sql: str, params: tuple = ()) -> dict | None:
    with connect() as conn:
        row = conn.execute(sql, params).fetchone()
    return dict(row) if row else None


def execute(sql: str, params: tuple = ()) -> int:
    with connect() as conn:
        cur = conn.execute(sql, params)
        return int(cur.lastrowid or 0)


def get_state(key: str) -> str | None:
    row = query_one("SELECT value FROM app_state WHERE key = ?", (key,))
    return row["value"] if row else None


def set_state(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO app_state (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )


def clear_state(key: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM app_state WHERE key = ?", (key,))
