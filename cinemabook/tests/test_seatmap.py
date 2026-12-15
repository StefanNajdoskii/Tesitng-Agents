"""Feature 3: seat map (core)."""

import pytest

from cinemabook import core
from cinemabook.errors import NotFoundError

EXPECTED_MAP = (
    "Screening 1: Dune on 2026-12-20 at 19:30\n"
    "    SCREEN\n"
    "    1  2  3  4\n"
    "A   .  X  .  .\n"
    "B   .  .  .  .\n"
    "C   .  .  .  X\n"
    "Legend: . free, X booked"
)


@pytest.fixture
def small_db(db):
    core.add_movie(db, "Dune")
    core.add_screening(db, 1, "2026-12-20", "19:30", 3, 4)
    core.book_seats(db, 1, "Ana", [{"seat": "A2"}])
    core.book_seats(db, 1, "Bob", [{"seat": "C4", "type": "child"}])
    return db


def test_seat_map_data(small_db):
    """3.3"""
    data = core.seat_map(small_db, 1)
    assert data["screening"] == core.get_screening(small_db, 1)
    assert data["capacity"] == 12
    assert data["free"] == 10
    assert [r["label"] for r in data["rows"]] == ["A", "B", "C"]
    assert data["rows"][0]["seats"][0] == {"seat": "A1", "number": 1, "booked": False}
    assert data["rows"][0]["seats"][1] == {"seat": "A2", "number": 2, "booked": True}
    assert data["rows"][2]["seats"][3] == {"seat": "C4", "number": 4, "booked": True}
    booked = [s["seat"] for r in data["rows"] for s in r["seats"] if s["booked"]]
    assert booked == ["A2", "C4"]


def test_render_seat_map_exact(small_db):
    """3.1"""
    text = core.render_seat_map(core.seat_map(small_db, 1))
    assert text == EXPECTED_MAP
    assert all(line == line.rstrip() for line in text.splitlines())


def test_render_big_hall_no_trailing_spaces(db):
    core.add_movie(db, "Big")
    core.add_screening(db, 1, "2026-12-20", "19:30", 26, 50)
    text = core.render_seat_map(core.seat_map(db, 1))
    lines = text.splitlines()
    assert len(lines) == 3 + 26 + 1
    assert lines[-2].startswith("Z ")
    assert lines[2].endswith(" 50")
    assert all(line == line.rstrip() for line in lines)


def test_seat_map_not_found(db):
    with pytest.raises(NotFoundError, match="not found"):
        core.seat_map(db, 99)
