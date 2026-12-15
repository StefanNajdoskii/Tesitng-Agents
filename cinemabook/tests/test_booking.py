"""Feature 4: booking seats (core)."""

import sqlite3
from contextlib import closing
from datetime import datetime

import pytest

from cinemabook import core
from cinemabook.db import connect
from cinemabook.errors import NotFoundError, SeatTakenError, ValidationError

ANA_SEATS = [{"seat": "A1"}, {"seat": "a2", "type": "child"}, {"seat": "A3", "type": "STUDENT"}]


def _seat_count(db):
    with closing(connect(db)) as conn:
        return conn.execute("SELECT COUNT(*) FROM booking_seats").fetchone()[0]


def test_book_seats_return_shape(dune_db):
    """4.1 / 4.11"""
    b = core.book_seats(dune_db, 1, "  Ana Petrova ", ANA_SEATS)
    assert set(b) == {"id", "screening_id", "customer_name", "created_at", "seats", "total_cents"}
    assert b["id"] == 1 and b["screening_id"] == 1
    assert b["customer_name"] == "Ana Petrova"
    assert b["seats"] == [
        {"seat": "A1", "type": "adult", "price_cents": 1000},
        {"seat": "A2", "type": "child", "price_cents": 600},
        {"seat": "A3", "type": "student", "price_cents": 800},
    ]
    assert b["total_cents"] == 2400
    datetime.fromisoformat(b["created_at"])  # valid ISO timestamp
    assert len(b["created_at"]) == 19         # seconds precision
    assert core.list_bookings(dune_db, 1) == [b]


def test_seats_sorted_by_row_then_number(dune_db):
    b = core.book_seats(dune_db, 1, "X", [{"seat": "B2"}, {"seat": "A8"}, {"seat": "B1"}, {"seat": "A1"}])
    assert [s["seat"] for s in b["seats"]] == ["A1", "A8", "B1", "B2"]


def test_seat_taken_all_or_nothing(dune_db):
    """4.2"""
    core.book_seats(dune_db, 1, "Ana Petrova", ANA_SEATS)
    with pytest.raises(SeatTakenError, match="A3 is already booked"):
        core.book_seats(dune_db, 1, "Bob", [{"seat": "A3"}, {"seat": "A4"}])
    data = core.seat_map(dune_db, 1)
    a4 = data["rows"][0]["seats"][3]
    assert a4 == {"seat": "A4", "number": 4, "booked": False}
    assert len(core.list_bookings(dune_db, 1)) == 1
    assert _seat_count(dune_db) == 3


def test_seat_listed_twice(dune_db):
    """4.3"""
    with pytest.raises(ValidationError, match="listed twice"):
        core.book_seats(dune_db, 1, "Bob", [{"seat": "B1"}, {"seat": "b1", "type": "child"}])
    assert _seat_count(dune_db) == 0


@pytest.mark.parametrize("seat", ["F1", "A9", "A0", "Z1"])
def test_seat_does_not_exist(dune_db, seat):
    """4.4"""
    with pytest.raises(ValidationError, match="does not exist"):
        core.book_seats(dune_db, 1, "Bob", [{"seat": seat}])


def test_invalid_ticket_type(dune_db):
    """4.5"""
    with pytest.raises(ValidationError, match="ticket type"):
        core.book_seats(dune_db, 1, "Bob", [{"seat": "B1", "type": "senior"}])


@pytest.mark.parametrize("seat", ["1A", "", "AA1", "A", "A-1", None, "A1000"])
def test_invalid_seat_names(dune_db, seat):
    with pytest.raises(ValidationError):
        core.book_seats(dune_db, 1, "Bob", [{"seat": seat}])


@pytest.mark.parametrize("seats", [[], None, "A1", [42]])
def test_invalid_seat_lists(dune_db, seats):
    with pytest.raises(ValidationError):
        core.book_seats(dune_db, 1, "Bob", seats)


@pytest.mark.parametrize("name", ["", "  ", "x" * 101, None])
def test_invalid_customer_name(dune_db, name):
    """4.6"""
    with pytest.raises(ValidationError, match="name"):
        core.book_seats(dune_db, 1, name, [{"seat": "B1"}])


def test_unknown_screening(dune_db):
    """4.7"""
    with pytest.raises(NotFoundError, match="not found"):
        core.book_seats(dune_db, 99, "Bob", [{"seat": "A1"}])


def test_wrong_type_screening_id(dune_db):
    with pytest.raises(ValidationError):
        core.book_seats(dune_db, "1", "Bob", [{"seat": "A1"}])


def test_same_seat_in_two_screenings(dune_db):
    """4.9"""
    core.add_screening(dune_db, 1, "2026-12-21", "19:30", 5, 8)
    core.book_seats(dune_db, 1, "Ana", [{"seat": "A1"}])
    b = core.book_seats(dune_db, 2, "Bob", [{"seat": "A1"}])
    assert b["screening_id"] == 2


def test_price_snapshot_uses_screening_prices(db):
    core.add_movie(db, "Dune")
    core.add_screening(db, 1, "2026-12-20", "19:30", 2, 2,
                       price_adult=1250, price_child=0, price_student=950)
    b = core.book_seats(db, 1, "Ana", ["A1", "A2:child", "B1:student"])  # strings accepted too
    assert [s["price_cents"] for s in b["seats"]] == [1250, 0, 950]
    assert b["total_cents"] == 2200


def test_book_full_hall_then_no_seat_left(db):
    core.add_movie(db, "Tiny")
    core.add_screening(db, 1, "2026-12-20", "19:30", 1, 2)
    core.book_seats(db, 1, "Ana", [{"seat": "A1"}, {"seat": "A2"}])
    assert core.seat_map(db, 1)["free"] == 0
    with pytest.raises(SeatTakenError):
        core.book_seats(db, 1, "Bob", [{"seat": "A2"}])


def test_list_bookings_not_found(db):
    with pytest.raises(NotFoundError):
        core.list_bookings(db, 99)


def test_list_bookings_empty(dune_db):
    assert core.list_bookings(dune_db, 1) == []


@pytest.mark.parametrize(
    "spec, expected",
    [("a2:child", {"seat": "A2", "type": "child"}),
     ("A5", {"seat": "A5", "type": "adult"}),
     ("b10:STUDENT", {"seat": "B10", "type": "student"}),
     ("c3:adult", {"seat": "C3", "type": "adult"})],
)
def test_parse_seat_spec(spec, expected):
    assert core.parse_seat_spec(spec) == expected


@pytest.mark.parametrize("spec", ["1A", "B1:senior", "", ":child", "A1:"])
def test_parse_seat_spec_invalid(spec):
    with pytest.raises(ValidationError):
        core.parse_seat_spec(spec)


def test_db_unique_error_becomes_seat_taken(dune_db, monkeypatch):
    """Assumption 3(b): an IntegrityError from the UNIQUE constraint becomes SeatTakenError.

    Simulate a race by hiding already-booked seats from the code-level check.
    """
    core.book_seats(dune_db, 1, "Ana", [{"seat": "A1"}])
    monkeypatch.setattr(core, "_booked_seats", lambda conn, sid: set())
    with pytest.raises(SeatTakenError, match="A1 is already booked"):
        core.book_seats(dune_db, 1, "Bob", [{"seat": "A2"}, {"seat": "A1"}])
    monkeypatch.undo()
    # nothing of Bob's booking was saved
    assert [b["customer_name"] for b in core.list_bookings(dune_db, 1)] == ["Ana"]
    assert _seat_count(dune_db) == 1


def test_sqlite_integrity_error_not_leaked(dune_db):
    core.book_seats(dune_db, 1, "Ana", [{"seat": "A1"}])
    try:
        core.book_seats(dune_db, 1, "Bob", [{"seat": "A1"}])
    except sqlite3.IntegrityError:  # pragma: no cover
        pytest.fail("raw IntegrityError leaked")
    except SeatTakenError:
        pass
