"""SQLite database access: path resolution, connection and schema."""

import os
import sqlite3
from pathlib import Path

DEFAULT_DB = "cinemabook.db"
ENV_VAR = "CINEMABOOK_DB"

SCHEMA = """
CREATE TABLE IF NOT EXISTS movies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS screenings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    movie_id INTEGER NOT NULL REFERENCES movies(id),
    date TEXT NOT NULL,
    time TEXT NOT NULL,
    rows INTEGER NOT NULL CHECK (rows BETWEEN 1 AND 26),
    seats_per_row INTEGER NOT NULL CHECK (seats_per_row BETWEEN 1 AND 50),
    price_adult INTEGER NOT NULL CHECK (price_adult >= 0),
    price_child INTEGER NOT NULL CHECK (price_child >= 0),
    price_student INTEGER NOT NULL CHECK (price_student >= 0)
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    screening_id INTEGER NOT NULL REFERENCES screenings(id),
    customer_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS booking_seats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    screening_id INTEGER NOT NULL REFERENCES screenings(id),
    row_label TEXT NOT NULL,
    seat_number INTEGER NOT NULL,
    ticket_type TEXT NOT NULL CHECK (ticket_type IN ('adult','child','student')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    UNIQUE (screening_id, row_label, seat_number)
);
"""


def resolve_db_path(cli_value: str | None = None) -> Path:
    """Return the database path: --db value, else $CINEMABOOK_DB, else ./cinemabook.db."""
    if cli_value:
        return Path(cli_value)
    env_value = os.environ.get(ENV_VAR)
    if env_value:
        return Path(env_value)
    return Path(DEFAULT_DB)


def connect(db_path: str | os.PathLike) -> sqlite3.Connection:
    """Open the database, enable foreign keys, set Row factory and ensure the schema."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
