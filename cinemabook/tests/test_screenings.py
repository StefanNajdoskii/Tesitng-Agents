"""Feature 2: screenings (core)."""

import pytest

from cinemabook import core
from cinemabook.errors import NotFoundError, ValidationError

KEYS = {"id", "movie_id", "title", "date", "time", "rows", "seats_per_row",
        "price_adult", "price_child", "price_student"}


def test_add_screening_defaults(db):
    """2.1 / 2.9: default prices and return shape."""
    core.add_movie(db, "Dune")
    s = core.add_screening(db, 1, "2026-12-20", "19:30", 5, 8)
    assert set(s) == KEYS
    assert s == {"id": 1, "movie_id": 1, "title": "Dune", "date": "2026-12-20",
                 "time": "19:30", "rows": 5, "seats_per_row": 8,
                 "price_adult": 1000, "price_child": 600, "price_student": 800}


def test_add_screening_custom_prices(db):
    core.add_movie(db, "Dune")
    s = core.add_screening(db, 1, "2026-12-20", "19:30", 5, 8,
                           price_adult=1250, price_child=700, price_student=950)
    assert (s["price_adult"], s["price_child"], s["price_student"]) == (1250, 700, 950)
    assert core.get_screening(db, 1) == s


def test_unknown_movie(db):
    with pytest.raises(NotFoundError, match="not found"):
        core.add_screening(db, 99, "2026-12-20", "19:30", 5, 8)


@pytest.mark.parametrize("date", ["2026-02-30", "20-12-2026", "2026-13-01", "", "2026/12/20", None])
def test_invalid_dates(db, date):
    core.add_movie(db, "Dune")
    with pytest.raises(ValidationError):
        core.add_screening(db, 1, date, "19:30", 5, 8)


def test_leap_day_and_past_date_ok(db):
    core.add_movie(db, "Dune")
    assert core.add_screening(db, 1, "2024-02-29", "00:00", 1, 1)["date"] == "2024-02-29"
    assert core.add_screening(db, 1, "1999-01-01", "23:59", 1, 1)["time"] == "23:59"


@pytest.mark.parametrize("time", ["25:00", "7pm", "24:00", "19:60", "7:30", "", None])
def test_invalid_times(db, time):
    core.add_movie(db, "Dune")
    with pytest.raises(ValidationError):
        core.add_screening(db, 1, "2026-12-20", time, 5, 8)


@pytest.mark.parametrize("rows, seats", [(0, 8), (27, 8), (5, 0), (5, 51), (-1, 8), ("5", 8), (5, 2.5), (True, 8)])
def test_invalid_sizes(db, rows, seats):
    core.add_movie(db, "Dune")
    with pytest.raises(ValidationError):
        core.add_screening(db, 1, "2026-12-20", "19:30", rows, seats)


def test_max_size_ok(db):
    core.add_movie(db, "Dune")
    s = core.add_screening(db, 1, "2026-12-20", "19:30", 26, 50)
    assert core.seat_map(db, s["id"])["capacity"] == 1300


@pytest.mark.parametrize("price", [-1, 1_000_000, "10", 1.5])
def test_invalid_core_prices(db, price):
    core.add_movie(db, "Dune")
    with pytest.raises(ValidationError):
        core.add_screening(db, 1, "2026-12-20", "19:30", 5, 8, price_adult=price)


def test_get_screening_not_found(db):
    with pytest.raises(NotFoundError):
        core.get_screening(db, 99)


def test_list_screenings_sorted_and_filtered(db):
    core.add_movie(db, "Dune")
    core.add_movie(db, "Alien")
    core.add_screening(db, 1, "2026-12-21", "10:00", 2, 2)   # id 1
    core.add_screening(db, 2, "2026-12-20", "20:00", 2, 2)   # id 2
    core.add_screening(db, 1, "2026-12-20", "18:00", 2, 2)   # id 3
    core.add_screening(db, 2, "2026-12-20", "18:00", 2, 2)   # id 4
    assert [s["id"] for s in core.list_screenings(db)] == [3, 4, 2, 1]
    assert [s["id"] for s in core.list_screenings(db, movie_id=1)] == [3, 1]
    first = core.list_screenings(db)[0]
    assert set(first) == KEYS | {"capacity", "free"}
    assert first["capacity"] == 4 and first["free"] == 4


def test_list_screenings_free_counts_bookings(dune_db):
    core.book_seats(dune_db, 1, "Ana", [{"seat": "A1"}, {"seat": "B2"}])
    s = core.list_screenings(dune_db)[0]
    assert (s["capacity"], s["free"]) == (40, 38)


def test_list_screenings_empty(db):
    assert core.list_screenings(db) == []
