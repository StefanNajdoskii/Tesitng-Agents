"""Business logic for cinemabook.

Every public function takes ``db_path`` as its first argument and returns
plain JSON-ready dicts/lists. The CLI and the web page both call these.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date as _date
from datetime import datetime
from typing import Any

from cinemabook.db import connect
from cinemabook.errors import NotFoundError, SeatTakenError, ValidationError

TICKET_TYPES: tuple[str, ...] = ("adult", "child", "student")
DEFAULT_PRICES: dict[str, int] = {"adult": 1000, "child": 600, "student": 800}
MAX_ROWS = 26
MAX_SEATS_PER_ROW = 50
MAX_TITLE_LEN = 100
MAX_NAME_LEN = 100
MAX_PRICE_CENTS = 999_999

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_TIME_RE = re.compile(r"([01]\d|2[0-3]):[0-5]\d", re.ASCII)
_SEAT_RE = re.compile(r"([A-Za-z])(\d{1,3})", re.ASCII)


# --------------------------------------------------------------------------
# Connection helper
# --------------------------------------------------------------------------

@contextmanager
def _open(db_path: str | os.PathLike[str]) -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on success, roll back on error, always close."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------

def _check_id(value: Any, what: str) -> int:
    """Return value as a positive int id, or raise ValidationError."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{what} id must be a whole number")
    return value


def _clean_text(value: Any, what: str, max_len: int) -> str:
    """Trim a text field and check its length is 1..max_len."""
    if not isinstance(value, str):
        raise ValidationError(f"{what} must be text")
    text = value.strip()
    if not text:
        raise ValidationError(f"{what} must not be empty")
    if len(text) > max_len:
        raise ValidationError(f"{what} must be at most {max_len} characters")
    return text


def validate_title(title: Any) -> str:
    """Return a trimmed movie title (1..100 characters) or raise ValidationError."""
    return _clean_text(title, "Movie title", MAX_TITLE_LEN)


def validate_customer_name(name: Any) -> str:
    """Return a trimmed customer name (1..100 characters) or raise ValidationError."""
    return _clean_text(name, "Customer name", MAX_NAME_LEN)


def validate_date(value: Any) -> str:
    """Check a 'YYYY-MM-DD' string is a real calendar date and return it."""
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value.strip()):
        raise ValidationError(f"Invalid date '{value}': use YYYY-MM-DD")
    text = value.strip()
    try:
        _date.fromisoformat(text)
    except ValueError:
        raise ValidationError(f"Invalid date '{value}': not a real calendar date") from None
    return text


def validate_time(value: Any) -> str:
    """Check an 'HH:MM' 24-hour time string (00:00..23:59) and return it."""
    if not isinstance(value, str) or not _TIME_RE.fullmatch(value.strip()):
        raise ValidationError(f"Invalid time '{value}': use HH:MM (00:00 to 23:59)")
    return value.strip()


def _check_int_range(value: Any, what: str, low: int, high: int) -> int:
    """Check value is an int within [low, high]."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{what} must be a whole number")
    if not low <= value <= high:
        raise ValidationError(f"{what} must be between {low} and {high}")
    return value


def _check_price(value: Any, what: str) -> int:
    """Check a price in cents is an int from 0 to 999999."""
    return _check_int_range(value, f"{what} price (cents)", 0, MAX_PRICE_CENTS)


def row_label(index: int) -> str:
    """Return the row letter for a 1-based row index (1 -> 'A')."""
    return chr(ord("A") + index - 1)


def _row_index(label: str) -> int:
    """Return the 1-based index of a row letter ('A' -> 1)."""
    return ord(label) - ord("A") + 1


def normalize_ticket_type(value: Any) -> str:
    """Return a lowercase ticket type or raise ValidationError."""
    if value is None:
        return "adult"
    text = str(value).strip().lower()
    if text not in TICKET_TYPES:
        raise ValidationError(
            f"Invalid ticket type '{value}': use adult, child or student"
        )
    return text


def parse_seat(value: Any) -> tuple[str, int]:
    """Parse a seat name like 'a5' into ('A', 5). Raises ValidationError."""
    text = str(value).strip() if value is not None else ""
    match = _SEAT_RE.fullmatch(text)
    if not match:
        raise ValidationError(
            f"Invalid seat '{value}': use a row letter followed by a seat number, e.g. A5"
        )
    return match.group(1).upper(), int(match.group(2))


def parse_seat_spec(spec: str) -> dict[str, str]:
    """Parse a CLI seat spec like 'a2:child' into {'seat': 'A2', 'type': 'child'}.

    Without a ':type' suffix the ticket type is 'adult'.
    """
    text = str(spec).strip()
    seat_part, sep, type_part = text.partition(":")
    label, number = parse_seat(seat_part)
    ticket_type = normalize_ticket_type(type_part if sep else None)
    return {"seat": f"{label}{number}", "type": ticket_type}


# --------------------------------------------------------------------------
# Movies
# --------------------------------------------------------------------------

def add_movie(db_path: str | os.PathLike[str], title: str) -> dict[str, Any]:
    """Add a movie and return {'id', 'title'}. Titles are unique (case-insensitive)."""
    clean = validate_title(title)
    with _open(db_path) as conn:
        try:
            cur = conn.execute("INSERT INTO movies (title) VALUES (?)", (clean,))
        except sqlite3.IntegrityError:
            raise ValidationError(f"Movie '{clean}' already exists") from None
        return {"id": int(cur.lastrowid), "title": clean}


def list_movies(db_path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    """Return all movies sorted by id."""
    with _open(db_path) as conn:
        rows = conn.execute("SELECT id, title FROM movies ORDER BY id").fetchall()
    return [{"id": r["id"], "title": r["title"]} for r in rows]


def _get_movie(conn: sqlite3.Connection, movie_id: int) -> sqlite3.Row:
    """Return the movie row or raise NotFoundError."""
    row = conn.execute("SELECT id, title FROM movies WHERE id = ?", (movie_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Movie {movie_id} not found")
    return row


# --------------------------------------------------------------------------
# Screenings
# --------------------------------------------------------------------------

_SCREENING_SELECT = """
SELECT s.id, s.movie_id, m.title, s.date, s.time, s.rows, s.seats_per_row,
       s.price_adult, s.price_child, s.price_student
FROM screenings s JOIN movies m ON m.id = s.movie_id
"""


def _screening_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a screening row to the public dict shape."""
    return {
        "id": row["id"],
        "movie_id": row["movie_id"],
        "title": row["title"],
        "date": row["date"],
        "time": row["time"],
        "rows": row["rows"],
        "seats_per_row": row["seats_per_row"],
        "price_adult": row["price_adult"],
        "price_child": row["price_child"],
        "price_student": row["price_student"],
    }


def _fetch_screening(conn: sqlite3.Connection, screening_id: Any) -> dict[str, Any]:
    """Return a screening dict or raise NotFoundError."""
    sid = _check_id(screening_id, "Screening")
    row = conn.execute(_SCREENING_SELECT + " WHERE s.id = ?", (sid,)).fetchone()
    if row is None:
        raise NotFoundError(f"Screening {sid} not found")
    return _screening_dict(row)


def _booked_count(conn: sqlite3.Connection, screening_id: int) -> int:
    """Return how many seats are booked for a screening."""
    row = conn.execute(
        "SELECT COUNT(*) FROM booking_seats WHERE screening_id = ?", (screening_id,)
    ).fetchone()
    return int(row[0])


def add_screening(
    db_path: str | os.PathLike[str],
    movie_id: int,
    date: str,
    time: str,
    rows: int,
    seats_per_row: int,
    price_adult: int = DEFAULT_PRICES["adult"],
    price_child: int = DEFAULT_PRICES["child"],
    price_student: int = DEFAULT_PRICES["student"],
) -> dict[str, Any]:
    """Add a screening of a movie and return it as a dict. Prices are in cents."""
    mid = _check_id(movie_id, "Movie")
    clean_date = validate_date(date)
    clean_time = validate_time(time)
    n_rows = _check_int_range(rows, "Rows", 1, MAX_ROWS)
    n_seats = _check_int_range(seats_per_row, "Seats per row", 1, MAX_SEATS_PER_ROW)
    p_adult = _check_price(price_adult, "Adult")
    p_child = _check_price(price_child, "Child")
    p_student = _check_price(price_student, "Student")
    with _open(db_path) as conn:
        _get_movie(conn, mid)
        cur = conn.execute(
            "INSERT INTO screenings (movie_id, date, time, rows, seats_per_row,"
            " price_adult, price_child, price_student) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (mid, clean_date, clean_time, n_rows, n_seats, p_adult, p_child, p_student),
        )
        return _fetch_screening(conn, int(cur.lastrowid))


def get_screening(db_path: str | os.PathLike[str], screening_id: int) -> dict[str, Any]:
    """Return one screening dict or raise NotFoundError."""
    with _open(db_path) as conn:
        return _fetch_screening(conn, screening_id)


def list_screenings(
    db_path: str | os.PathLike[str], movie_id: int | None = None
) -> list[dict[str, Any]]:
    """Return screenings sorted by date, time, id, each with 'capacity' and 'free'.

    If movie_id is given, only that movie's screenings are returned
    (NotFoundError if the movie does not exist).
    """
    with _open(db_path) as conn:
        sql = _SCREENING_SELECT
        params: tuple[Any, ...] = ()
        if movie_id is not None:
            mid = _check_id(movie_id, "Movie")
            _get_movie(conn, mid)
            sql += " WHERE s.movie_id = ?"
            params = (mid,)
        sql += " ORDER BY s.date, s.time, s.id"
        result = []
        for row in conn.execute(sql, params).fetchall():
            item = _screening_dict(row)
            capacity = item["rows"] * item["seats_per_row"]
            item["capacity"] = capacity
            item["free"] = capacity - _booked_count(conn, item["id"])
            result.append(item)
    return result


# --------------------------------------------------------------------------
# Seat map
# --------------------------------------------------------------------------

def _booked_seats(conn: sqlite3.Connection, screening_id: int) -> set[tuple[str, int]]:
    """Return the set of (row_label, seat_number) booked for a screening."""
    rows = conn.execute(
        "SELECT row_label, seat_number FROM booking_seats WHERE screening_id = ?",
        (screening_id,),
    ).fetchall()
    return {(r["row_label"], r["seat_number"]) for r in rows}


def seat_map(db_path: str | os.PathLike[str], screening_id: int) -> dict[str, Any]:
    """Return the seat map data for a screening."""
    with _open(db_path) as conn:
        screening = _fetch_screening(conn, screening_id)
        booked = _booked_seats(conn, screening["id"])
    rows = []
    for r in range(1, screening["rows"] + 1):
        label = row_label(r)
        seats = [
            {"seat": f"{label}{n}", "number": n, "booked": (label, n) in booked}
            for n in range(1, screening["seats_per_row"] + 1)
        ]
        rows.append({"label": label, "seats": seats})
    capacity = screening["rows"] * screening["seats_per_row"]
    return {
        "screening": screening,
        "rows": rows,
        "capacity": capacity,
        "free": capacity - len(booked),
    }


def screening_heading(screening: dict[str, Any]) -> str:
    """Return 'Screening ID: TITLE on DATE at TIME'."""
    return (
        f"Screening {screening['id']}: {screening['title']} "
        f"on {screening['date']} at {screening['time']}"
    )


def render_seat_map(data: dict[str, Any]) -> str:
    """Render seat map data (from seat_map) as text. Lines have no trailing spaces."""
    screening = data["screening"]
    numbers = range(1, screening["seats_per_row"] + 1)
    header = "  " + "".join(f"{n:>3}" for n in numbers)
    lines = [
        screening_heading(screening),
        "SCREEN".center(len(header)).rstrip(),
        header,
    ]
    for row in data["rows"]:
        symbols = "".join(f"{'X' if s['booked'] else '.':>3}" for s in row["seats"])
        lines.append(f"{row['label']} {symbols}".rstrip())
    lines.append("Legend: . free, X booked")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Bookings
# --------------------------------------------------------------------------

def _normalize_request(seats: Any) -> list[tuple[str, int, str]]:
    """Turn a list of seat requests into (row_label, number, type) tuples.

    Each item may be a dict {'seat': 'A1', 'type': 'child'} (type optional)
    or a seat spec string like 'A1:child'.
    """
    if not isinstance(seats, (list, tuple)) or not seats:
        raise ValidationError("Choose at least one seat")
    result = []
    for item in seats:
        if isinstance(item, str):
            spec = parse_seat_spec(item)
            label, number = parse_seat(spec["seat"])
            ticket_type = spec["type"]
        elif isinstance(item, dict):
            label, number = parse_seat(item.get("seat"))
            ticket_type = normalize_ticket_type(item.get("type"))
        else:
            raise ValidationError(f"Invalid seat request: {item!r}")
        result.append((label, number, ticket_type))
    return result


def _seat_sort_key(seat: dict[str, Any]) -> tuple[str, int]:
    """Sort key for seat dicts: row letter, then seat number."""
    label, number = parse_seat(seat["seat"])
    return label, number


def _load_booking(conn: sqlite3.Connection, booking_row: sqlite3.Row) -> dict[str, Any]:
    """Build the public booking dict (with seats and total) from a bookings row."""
    seat_rows = conn.execute(
        "SELECT row_label, seat_number, ticket_type, price_cents FROM booking_seats"
        " WHERE booking_id = ? ORDER BY row_label, seat_number",
        (booking_row["id"],),
    ).fetchall()
    seats = [
        {
            "seat": f"{r['row_label']}{r['seat_number']}",
            "type": r["ticket_type"],
            "price_cents": r["price_cents"],
        }
        for r in seat_rows
    ]
    return {
        "id": booking_row["id"],
        "screening_id": booking_row["screening_id"],
        "customer_name": booking_row["customer_name"],
        "created_at": booking_row["created_at"],
        "seats": seats,
        "total_cents": sum(s["price_cents"] for s in seats),
    }


def book_seats(
    db_path: str | os.PathLike[str],
    screening_id: int,
    customer_name: str,
    seats: list[dict[str, str]],
) -> dict[str, Any]:
    """Book one or more seats for a customer, all-or-nothing.

    ``seats`` is a list of {'seat': 'A1', 'type': 'adult'} dicts (type optional).
    Raises ValidationError, NotFoundError or SeatTakenError; on any error
    nothing is saved.
    """
    name = validate_customer_name(customer_name)
    requested = _normalize_request(seats)
    with _open(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        screening = _fetch_screening(conn, screening_id)
        seen: set[tuple[str, int]] = set()
        for label, number, _ in requested:
            seat_name = f"{label}{number}"
            if _row_index(label) > screening["rows"] or not 1 <= number <= screening["seats_per_row"]:
                raise ValidationError(
                    f"Seat {seat_name} does not exist in this hall "
                    f"({screening['rows']} rows x {screening['seats_per_row']} seats)"
                )
            if (label, number) in seen:
                raise ValidationError(f"Seat {seat_name} is listed twice")
            seen.add((label, number))
        booked = _booked_seats(conn, screening["id"])
        taken = [f"{label}{number}" for label, number, _ in requested if (label, number) in booked]
        if taken:
            raise SeatTakenError(", ".join(f"Seat {s} is already booked" for s in taken))
        created_at = datetime.now().isoformat(timespec="seconds")
        cur = conn.execute(
            "INSERT INTO bookings (screening_id, customer_name, created_at) VALUES (?, ?, ?)",
            (screening["id"], name, created_at),
        )
        booking_id = int(cur.lastrowid)
        prices = {
            "adult": screening["price_adult"],
            "child": screening["price_child"],
            "student": screening["price_student"],
        }
        for label, number, ticket_type in requested:
            try:
                conn.execute(
                    "INSERT INTO booking_seats (booking_id, screening_id, row_label,"
                    " seat_number, ticket_type, price_cents) VALUES (?, ?, ?, ?, ?, ?)",
                    (booking_id, screening["id"], label, number, ticket_type, prices[ticket_type]),
                )
            except sqlite3.IntegrityError:
                raise SeatTakenError(f"Seat {label}{number} is already booked") from None
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        return _load_booking(conn, row)


def list_bookings(db_path: str | os.PathLike[str], screening_id: int) -> list[dict[str, Any]]:
    """Return all bookings of a screening sorted by id (NotFoundError if no screening)."""
    with _open(db_path) as conn:
        screening = _fetch_screening(conn, screening_id)
        rows = conn.execute(
            "SELECT * FROM bookings WHERE screening_id = ? ORDER BY id", (screening["id"],)
        ).fetchall()
        return [_load_booking(conn, r) for r in rows]


def cancel_booking(db_path: str | os.PathLike[str], booking_id: int) -> dict[str, Any]:
    """Delete a booking and its seats. Returns seats freed and refund in cents."""
    bid = _check_id(booking_id, "Booking")
    with _open(db_path) as conn:
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (bid,)).fetchone()
        if row is None:
            raise NotFoundError(f"Booking {bid} not found")
        booking = _load_booking(conn, row)
        conn.execute("DELETE FROM bookings WHERE id = ?", (bid,))
    return {
        "id": booking["id"],
        "screening_id": booking["screening_id"],
        "seats_freed": len(booking["seats"]),
        "refund_cents": booking["total_cents"],
    }


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

def screening_report(db_path: str | os.PathLike[str], screening_id: int) -> dict[str, Any]:
    """Return sales numbers for one screening."""
    with _open(db_path) as conn:
        screening = _fetch_screening(conn, screening_id)
        sid = screening["id"]
        sold_by_type = {t: 0 for t in TICKET_TYPES}
        for r in conn.execute(
            "SELECT ticket_type, COUNT(*) AS n FROM booking_seats"
            " WHERE screening_id = ? GROUP BY ticket_type",
            (sid,),
        ).fetchall():
            sold_by_type[r["ticket_type"]] = int(r["n"])
        revenue = conn.execute(
            "SELECT COALESCE(SUM(price_cents), 0) FROM booking_seats WHERE screening_id = ?",
            (sid,),
        ).fetchone()[0]
        n_bookings = conn.execute(
            "SELECT COUNT(*) FROM bookings WHERE screening_id = ?", (sid,)
        ).fetchone()[0]
    capacity = screening["rows"] * screening["seats_per_row"]
    sold = sum(sold_by_type.values())
    return {
        "screening": screening,
        "capacity": capacity,
        "sold": sold,
        "free": capacity - sold,
        "sold_by_type": sold_by_type,
        "revenue_cents": int(revenue),
        "bookings": int(n_bookings),
    }
