"""Feature 6: screening report (core)."""

import pytest

from cinemabook import core
from cinemabook.errors import NotFoundError

ANA_SEATS = [{"seat": "A1"}, {"seat": "A2", "type": "child"}, {"seat": "A3", "type": "student"}]


def test_report_with_booking(dune_db):
    """6.5"""
    core.book_seats(dune_db, 1, "Ana Petrova", ANA_SEATS)
    assert core.screening_report(dune_db, 1) == {
        "screening": core.get_screening(dune_db, 1),
        "capacity": 40,
        "sold": 3,
        "free": 37,
        "sold_by_type": {"adult": 1, "child": 1, "student": 1},
        "revenue_cents": 2400,
        "bookings": 1,
    }


def test_report_empty(dune_db):
    r = core.screening_report(dune_db, 1)
    assert (r["sold"], r["free"], r["revenue_cents"], r["bookings"]) == (0, 40, 0, 0)
    assert r["sold_by_type"] == {"adult": 0, "child": 0, "student": 0}


def test_report_after_cancel(dune_db):
    """6.3"""
    core.book_seats(dune_db, 1, "Ana Petrova", ANA_SEATS)
    core.book_seats(dune_db, 1, "Bob", [{"seat": "B1"}, {"seat": "B2"}])
    core.cancel_booking(dune_db, 1)
    r = core.screening_report(dune_db, 1)
    assert r["sold"] == 2 and r["free"] == 38
    assert r["sold_by_type"] == {"adult": 2, "child": 0, "student": 0}
    assert r["revenue_cents"] == 2000 and r["bookings"] == 1


def test_report_only_counts_own_screening(dune_db):
    core.add_screening(dune_db, 1, "2026-12-21", "10:00", 5, 8)
    core.book_seats(dune_db, 2, "Other", [{"seat": "A1"}])
    assert core.screening_report(dune_db, 1)["sold"] == 0


def test_report_not_found(db):
    with pytest.raises(NotFoundError, match="not found"):
        core.screening_report(db, 99)
