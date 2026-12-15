"""Command line interface for cinemabook.

The CLI only parses arguments, calls functions in ``core`` and prints results.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import Any, Callable

from cinemabook import __version__, core
from cinemabook.db import resolve_db_path
from cinemabook.errors import CinemaError
from cinemabook.money import format_money, parse_money


# --------------------------------------------------------------------------
# Formatting (pure functions, easy to test)
# --------------------------------------------------------------------------

def format_movie_line(movie: dict[str, Any]) -> str:
    """Return 'ID  TITLE'."""
    return f"{movie['id']}  {movie['title']}"


def format_screening_added(s: dict[str, Any]) -> str:
    """Return the confirmation line for a new screening."""
    return (
        f"Added screening {s['id']}: {s['title']} on {s['date']} at {s['time']} "
        f"({s['rows']} rows x {s['seats_per_row']} seats)"
    )


def format_screening_line(s: dict[str, Any]) -> str:
    """Return 'ID  DATE TIME  TITLE  ROWSxSEATS  free F/C'."""
    return (
        f"{s['id']}  {s['date']} {s['time']}  {s['title']}  "
        f"{s['rows']}x{s['seats_per_row']}  free {s['free']}/{s['capacity']}"
    )


def format_booking(b: dict[str, Any]) -> str:
    """Return the multi-line booking confirmation."""
    lines = [f"Booking {b['id']} for {b['customer_name']}"]
    for seat in b["seats"]:
        lines.append(f"  {seat['seat']} {seat['type']} {format_money(seat['price_cents'])}")
    lines.append(f"Total: {format_money(b['total_cents'])}")
    return "\n".join(lines)


def format_booking_line(b: dict[str, Any]) -> str:
    """Return 'ID  NAME  SEATS  TOTAL'."""
    seats = " ".join(s["seat"] for s in b["seats"])
    return f"{b['id']}  {b['customer_name']}  {seats}  {format_money(b['total_cents'])}"


def format_cancel(result: dict[str, Any]) -> str:
    """Return 'Cancelled booking ID (N seats freed)'."""
    n = result["seats_freed"]
    word = "seat" if n == 1 else "seats"
    return f"Cancelled booking {result['id']} ({n} {word} freed)"


def format_report(r: dict[str, Any]) -> str:
    """Return the multi-line screening report."""
    by_type = r["sold_by_type"]
    return "\n".join(
        [
            core.screening_heading(r["screening"]),
            f"Capacity: {r['capacity']}",
            f"Sold: {r['sold']} (adult {by_type['adult']}, child {by_type['child']}, "
            f"student {by_type['student']})",
            f"Free: {r['free']}",
            f"Revenue: {format_money(r['revenue_cents'])}",
        ]
    )


# --------------------------------------------------------------------------
# Command handlers: each returns the text to print
# --------------------------------------------------------------------------

def cmd_movie_add(db: Path, args: argparse.Namespace) -> str:
    """Handle `movie add TITLE`."""
    movie = core.add_movie(db, args.title)
    return f"Added movie {movie['id']}: {movie['title']}"


def cmd_movie_list(db: Path, args: argparse.Namespace) -> str:
    """Handle `movie list`."""
    movies = core.list_movies(db)
    if not movies:
        return "No movies yet."
    return "\n".join(format_movie_line(m) for m in movies)


def cmd_screening_add(db: Path, args: argparse.Namespace) -> str:
    """Handle `screening add`."""
    prices = {}
    for kind in ("adult", "child", "student"):
        raw = getattr(args, kind)
        if raw is not None:
            prices[f"price_{kind}"] = parse_money(raw)
    screening = core.add_screening(
        db, args.movie_id, args.date, args.time, args.rows, args.seats, **prices
    )
    return format_screening_added(screening)


def cmd_screening_list(db: Path, args: argparse.Namespace) -> str:
    """Handle `screening list [--movie ID]`."""
    screenings = core.list_screenings(db, args.movie)
    if not screenings:
        return "No screenings yet."
    return "\n".join(format_screening_line(s) for s in screenings)


def cmd_seats(db: Path, args: argparse.Namespace) -> str:
    """Handle `seats SCREENING_ID`."""
    return core.render_seat_map(core.seat_map(db, args.screening_id))


def cmd_book(db: Path, args: argparse.Namespace) -> str:
    """Handle `book SCREENING_ID --name NAME SEAT [SEAT ...]`."""
    seats = [core.parse_seat_spec(spec) for spec in args.seats]
    booking = core.book_seats(db, args.screening_id, args.name, seats)
    return format_booking(booking)


def cmd_bookings(db: Path, args: argparse.Namespace) -> str:
    """Handle `bookings SCREENING_ID`."""
    bookings = core.list_bookings(db, args.screening_id)
    if not bookings:
        return "No bookings yet."
    return "\n".join(format_booking_line(b) for b in bookings)


def cmd_cancel(db: Path, args: argparse.Namespace) -> str:
    """Handle `cancel BOOKING_ID`."""
    return format_cancel(core.cancel_booking(db, args.booking_id))


def cmd_report(db: Path, args: argparse.Namespace) -> str:
    """Handle `report SCREENING_ID`."""
    return format_report(core.screening_report(db, args.screening_id))


def cmd_web(db: Path, args: argparse.Namespace) -> str:
    """Handle `web [--port N] [--no-browser]`: serve the web page until Ctrl+C."""
    from cinemabook import web

    web.run(db, args.port, open_browser=not args.no_browser)
    return ""


# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------

def _db_parent() -> argparse.ArgumentParser:
    """Parent parser so `--db` also works after the subcommand."""
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument(
        "--db",
        metavar="PATH",
        default=argparse.SUPPRESS,
        help="SQLite database file (default: $CINEMABOOK_DB or ./cinemabook.db)",
    )
    return parent


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser with all subcommands."""
    parent = _db_parent()
    parser = argparse.ArgumentParser(
        prog="cinemabook",
        description="Book cinema seats, manage movies and screenings, see sales reports.",
    )
    parser.add_argument(
        "--db",
        metavar="PATH",
        default=None,
        help="SQLite database file (default: $CINEMABOOK_DB or ./cinemabook.db)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)

    # movie
    movie = sub.add_parser("movie", help="add or list movies", parents=[parent])
    movie_sub = movie.add_subparsers(dest="action", metavar="ACTION", required=True)
    p = movie_sub.add_parser("add", help="add a movie", parents=[parent])
    p.add_argument("title", help="movie title (1 to 100 characters)")
    p.set_defaults(func=cmd_movie_add)
    p = movie_sub.add_parser("list", help="list movies", parents=[parent])
    p.set_defaults(func=cmd_movie_list)

    # screening
    screening = sub.add_parser("screening", help="add or list screenings", parents=[parent])
    scr_sub = screening.add_subparsers(dest="action", metavar="ACTION", required=True)
    p = scr_sub.add_parser("add", help="add a screening", parents=[parent])
    p.add_argument("movie_id", type=int, help="movie id")
    p.add_argument("date", help="date as YYYY-MM-DD")
    p.add_argument("time", help="time as HH:MM (24h)")
    p.add_argument("--rows", type=int, required=True, help="number of rows (1-26)")
    p.add_argument("--seats", type=int, required=True, help="seats per row (1-50)")
    p.add_argument("--adult", metavar="PRICE", help="adult price (default 10.00)")
    p.add_argument("--child", metavar="PRICE", help="child price (default 6.00)")
    p.add_argument("--student", metavar="PRICE", help="student price (default 8.00)")
    p.set_defaults(func=cmd_screening_add)
    p = scr_sub.add_parser("list", help="list screenings", parents=[parent])
    p.add_argument("--movie", type=int, metavar="ID", help="only screenings of this movie")
    p.set_defaults(func=cmd_screening_list)

    # seats
    p = sub.add_parser("seats", help="show the seat map", parents=[parent])
    p.add_argument("screening_id", type=int, help="screening id")
    p.set_defaults(func=cmd_seats)

    # book
    p = sub.add_parser("book", help="book seats for a customer", parents=[parent])
    p.add_argument("screening_id", type=int, help="screening id")
    p.add_argument("--name", required=True, help="customer name")
    p.add_argument(
        "seats", nargs="+", metavar="SEAT",
        help="seat like A5, optionally with ticket type: A5:child, A5:student, A5:adult",
    )
    p.set_defaults(func=cmd_book)

    # bookings
    p = sub.add_parser("bookings", help="list bookings of a screening", parents=[parent])
    p.add_argument("screening_id", type=int, help="screening id")
    p.set_defaults(func=cmd_bookings)

    # cancel
    p = sub.add_parser("cancel", help="cancel a booking", parents=[parent])
    p.add_argument("booking_id", type=int, help="booking id")
    p.set_defaults(func=cmd_cancel)

    # report
    p = sub.add_parser("report", help="sales report for a screening", parents=[parent])
    p.add_argument("screening_id", type=int, help="screening id")
    p.set_defaults(func=cmd_report)

    # web
    p = sub.add_parser("web", help="open the web page with a clickable seat map", parents=[parent])
    p.add_argument("--port", type=int, default=8772, help="port on 127.0.0.1 (default 8772)")
    p.add_argument("--no-browser", action="store_true", help="do not open a browser")
    p.set_defaults(func=cmd_web)

    return parser


def _safe_output() -> None:
    """Avoid crashes when the console cannot encode some characters."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure: Callable[..., Any] | None = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


def main(argv: list[str] | None = None) -> int:
    """Run the CLI. Returns the exit code (0 ok, 1 error, 2 usage error)."""
    _safe_output()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # --help, --version or usage errors
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 2)
    db = resolve_db_path(args.db)
    try:
        output = args.func(db, args)
    except CinemaError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except sqlite3.Error as exc:
        print(f"Error: database problem with '{db}': {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if output:
        print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
