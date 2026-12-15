"""Tests for db.py: path resolution, schema, constraints, foreign keys, cascade."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from cinemabook import core
from cinemabook.db import connect, resolve_db_path


def test_resolve_default(monkeypatch):
    monkeypatch.delenv("CINEMABOOK_DB", raising=False)
    assert resolve_db_path(None) == Path("cinemabook.db")


def test_resolve_env(monkeypatch):
    monkeypatch.setenv("CINEMABOOK_DB", "from_env.db")
    assert resolve_db_path(None) == Path("from_env.db")


def test_resolve_cli_wins_over_env(monkeypatch):
    monkeypatch.setenv("CINEMABOOK_DB", "from_env.db")
    assert resolve_db_path("from_cli.db") == Path("from_cli.db")


def test_schema_created_and_foreign_keys_on(db):
    with closing(connect(db)) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"movies", "screenings", "bookings", "booking_seats"} <= tables
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    # connecting again is harmless (IF NOT EXISTS)
    with closing(connect(db)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0] == 0


def test_unique_seat_constraint_in_database(dune_db):
    """Feature 4.8: a direct duplicate insert into booking_seats raises IntegrityError."""
    core.book_seats(dune_db, 1, "Ana", [{"seat": "A1"}])
    with closing(connect(dune_db)) as conn:
        cur = conn.execute(
            "INSERT INTO bookings (screening_id, customer_name, created_at)"
            " VALUES (1, 'X', '2026-01-01T00:00:00')"
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO booking_seats (booking_id, screening_id, row_label, seat_number,"
                " ticket_type, price_cents) VALUES (?, 1, 'A', 1, 'adult', 1000)",
                (cur.lastrowid,),
            )
        conn.rollback()


def test_foreign_key_enforced(db):
    with closing(connect(db)) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO screenings (movie_id, date, time, rows, seats_per_row,"
                " price_adult, price_child, price_student)"
                " VALUES (42, '2026-01-01', '10:00', 1, 1, 0, 0, 0)"
            )


def test_check_constraints(dune_db):
    with closing(connect(dune_db)) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO screenings (movie_id, date, time, rows, seats_per_row,"
                " price_adult, price_child, price_student)"
                " VALUES (1, '2026-01-01', '10:00', 27, 1, 0, 0, 0)"
            )


def test_cascade_delete(dune_db):
    core.book_seats(dune_db, 1, "Ana", [{"seat": "A1"}, {"seat": "A2"}])
    with closing(connect(dune_db)) as conn:
        conn.execute("DELETE FROM bookings WHERE id = 1")
        conn.commit()
        assert conn.execute("SELECT COUNT(*) FROM booking_seats").fetchone()[0] == 0
