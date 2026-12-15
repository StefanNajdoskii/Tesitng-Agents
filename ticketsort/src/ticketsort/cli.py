"""Command line interface. Parses arguments and prints; all logic lives in core.py."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

from ticketsort import core, web
from ticketsort.errors import TicketSortError
from ticketsort.storage import resolve_store_path

Handler = Callable[[argparse.Namespace, Path], int]


def _plural(count: int, word: str) -> str:
    """Return '1 word' or 'N words' (simple English plural with an s)."""
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _ticket_count(count: int) -> str:
    """Return '(1 ticket)' or '(N tickets)'."""
    return f"({_plural(count, 'ticket')})"


def format_sort_result(result: dict[str, Any]) -> list[str]:
    """Build the output lines for the sort command."""
    lines: list[str] = []
    for group in result["groups"]:
        tickets = group["tickets"]
        lines.append(f"{group['code']}  {group['title']} {_ticket_count(len(tickets))}")
        lines.extend(f"  {code}" for code in tickets)
    unsorted = result["unsorted"]
    lines.append(f"{core.UNSORTED} {_ticket_count(len(unsorted))}")
    lines.extend(f"  {code}" for code in unsorted)
    return lines


def _cmd_movie_add(args: argparse.Namespace, store_path: Path) -> int:
    movie = core.add_movie(store_path, args.code, args.title)
    print(f"Added movie {movie['code']}: {movie['title']}")
    return 0


def _cmd_movie_list(args: argparse.Namespace, store_path: Path) -> int:
    movies = core.list_movies(store_path)
    if not movies:
        print("No movies yet.")
    for movie in movies:
        print(f"{movie['code']}  {movie['title']}")
    return 0


def _cmd_movie_remove(args: argparse.Namespace, store_path: Path) -> int:
    movie = core.remove_movie(store_path, args.code)
    print(f"Removed movie {movie['code']}")
    return 0


def _cmd_ticket_add(args: argparse.Namespace, store_path: Path) -> int:
    code = core.add_ticket(store_path, args.code)
    print(f"Added ticket {code}")
    return 0


def _cmd_ticket_import(args: argparse.Namespace, store_path: Path) -> int:
    result = core.import_tickets(store_path, args.file)
    for line_no in result["invalid_lines"]:
        print(f"line {line_no}: invalid ticket code", file=sys.stderr)
    print(
        f"Imported {_plural(result['imported'], 'ticket')}, "
        f"skipped {_plural(result['skipped_duplicates'], 'duplicate')}, "
        f"{_plural(len(result['invalid_lines']), 'invalid line')}."
    )
    return 0


def _cmd_ticket_list(args: argparse.Namespace, store_path: Path) -> int:
    tickets = core.list_tickets(store_path)
    if not tickets:
        print("No tickets yet.")
    for code in tickets:
        print(code)
    return 0


def _cmd_sort(args: argparse.Namespace, store_path: Path) -> int:
    result = core.sort_tickets(store_path)
    if not result["groups"] and not result["unsorted"]:
        print("No tickets yet.")
        return 0
    for line in format_sort_result(result):
        print(line)
    return 0


def _cmd_web(args: argparse.Namespace, store_path: Path) -> int:
    return web.run(store_path, args.port, open_browser=not args.no_browser)


def _port_number(raw: str) -> int:
    """argparse type for --port: a whole number from 1 to 65535."""
    try:
        port = int(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"port must be a number, got {raw!r}") from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"port must be from 1 to 65535, got {port}")
    return port


def _add_data_option(parser: argparse.ArgumentParser, default: Any) -> None:
    """Add the --data option. Subcommands use SUPPRESS so a top-level --data is not overwritten."""
    parser.add_argument(
        "--data",
        metavar="PATH",
        default=default,
        help="path to the JSON store file (default: $TICKETSORT_DATA or ticketsort-data.json)",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the full argument parser with all subcommands.

    To add a command later (for example `web`), call subparsers.add_parser(...)
    on the top-level subparsers and set a handler with set_defaults(handler=...).
    """
    parser = argparse.ArgumentParser(
        prog="ticketsort",
        description="Sort cinema ticket codes into movie groups.",
    )
    _add_data_option(parser, None)
    top = parser.add_subparsers(dest="command", metavar="COMMAND")

    # movie
    movie_p = top.add_parser("movie", help="manage movies")
    movie_p.set_defaults(_help_parser=movie_p)
    movie_sub = movie_p.add_subparsers(dest="action", metavar="ACTION")

    p = movie_sub.add_parser("add", help="add a movie")
    _add_data_option(p, argparse.SUPPRESS)
    p.add_argument("code", help="movie code, 1 to 10 letters or digits")
    p.add_argument("title", help="movie title")
    p.set_defaults(handler=_cmd_movie_add)

    p = movie_sub.add_parser("list", help="list movies")
    _add_data_option(p, argparse.SUPPRESS)
    p.set_defaults(handler=_cmd_movie_list)

    p = movie_sub.add_parser("remove", help="remove a movie (its tickets become unsorted)")
    _add_data_option(p, argparse.SUPPRESS)
    p.add_argument("code", help="movie code to remove")
    p.set_defaults(handler=_cmd_movie_remove)

    # ticket
    ticket_p = top.add_parser("ticket", help="add, import and list tickets")
    ticket_p.set_defaults(_help_parser=ticket_p)
    ticket_sub = ticket_p.add_subparsers(dest="action", metavar="ACTION")

    p = ticket_sub.add_parser("add", help="add one ticket")
    _add_data_option(p, argparse.SUPPRESS)
    p.add_argument("code", help="ticket code, e.g. AVT-0001")
    p.set_defaults(handler=_cmd_ticket_add)

    p = ticket_sub.add_parser("import", help="import ticket codes from a text file, one per line")
    _add_data_option(p, argparse.SUPPRESS)
    p.add_argument("file", help="path to the text file")
    p.set_defaults(handler=_cmd_ticket_import)

    p = ticket_sub.add_parser("list", help="list all ticket codes")
    _add_data_option(p, argparse.SUPPRESS)
    p.set_defaults(handler=_cmd_ticket_list)

    # sort
    p = top.add_parser("sort", help="show tickets grouped by movie")
    _add_data_option(p, argparse.SUPPRESS)
    p.set_defaults(handler=_cmd_sort)

    # web
    p = top.add_parser("web", help="open the web page (served on 127.0.0.1 only)")
    _add_data_option(p, argparse.SUPPRESS)
    p.add_argument(
        "--port",
        type=_port_number,
        default=web.DEFAULT_PORT,
        help=f"port to listen on (default: {web.DEFAULT_PORT})",
    )
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.set_defaults(handler=_cmd_web)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI with the given arguments (defaults to sys.argv[1:]). Returns the exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    if args.command is None:
        parser.print_help()
        return 2
    help_parser = getattr(args, "_help_parser", None)
    handler: Handler | None = getattr(args, "handler", None)
    if handler is None:
        (help_parser or parser).print_help(sys.stderr)
        return 2

    store_path = resolve_store_path(args.data)
    try:
        return handler(args, store_path)
    except TicketSortError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
