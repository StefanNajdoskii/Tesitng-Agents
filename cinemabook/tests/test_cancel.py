"""Feature 5: cancel booking (core)."""

import pytest

from cinemabook import core
from cinemabook.errors import NotFoundError, ValidationError

ANA_SEATS = [{"seat": "A1"}, {"seat": "A2", "type": "child"}, {"seat": "A3", "type": "student"}]


def test_cancel_returns_shape(dune_db):
    """5.4"""
    core.book_seats(dune_db, 1, "Ana Petrova", ANA_SEATS)
    assert core.cancel_booking(dune_db, 1) == {
        "id": 1, "screening_id": 1, "seats_freed": 3, "refund_cents": 2400}


def test_cancel_frees_seats(dune_db):
    """5.2"""
    core.book_seats(dune_db, 1, "Ana Petrova", ANA_SEATS)
    core.cancel_booking(dune_db, 1)
    assert core.list_bookings(dune_db, 1) == []
    assert core.seat_map(dune_db, 1)["free"] == 40
    b = core.book_seats(dune_db, 1, "Bob", [{"seat": "A1"}])
    assert b["id"] == 2
    assert [x["id"] for x in core.list_bookings(dune_db, 1)] == [2]


def test_cancel_twice_or_unknown(dune_db):
    """5.3"""
    core.book_seats(dune_db, 1, "Ana Petrova", ANA_SEATS)
    core.cancel_booking(dune_db, 1)
    with pytest.raises(NotFoundError, match="not found"):
        core.cancel_booking(dune_db, 1)
    with pytest.raises(NotFoundError, match="not found"):
        core.cancel_booking(dune_db, 99)


def test_cancel_wrong_type(dune_db):
    with pytest.raises(ValidationError):
        core.cancel_booking(dune_db, "1")


def test_cancel_only_affects_one_booking(dune_db):
    core.book_seats(dune_db, 1, "Ana", [{"seat": "A1"}])
    core.book_seats(dune_db, 1, "Bob", [{"seat": "B1"}])
    core.cancel_booking(dune_db, 1)
    assert [b["customer_name"] for b in core.list_bookings(dune_db, 1)] == ["Bob"]
