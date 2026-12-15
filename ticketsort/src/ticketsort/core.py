"""Core logic: validation, movie and ticket operations, and sorting.

No function in this module prints or reads sys.argv. Every public function takes
the store path first and returns plain JSON-serializable data.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ticketsort.errors import TicketSortError
from ticketsort.storage import load_store, save_store

__all__ = [
    "TicketSortError",
    "UNSORTED",
    "normalize_movie_code",
    "normalize_ticket_code",
    "validate_title",
    "match_movie_code",
    "list_movies",
    "add_movie",
    "remove_movie",
    "list_tickets",
    "add_ticket",
    "import_tickets",
    "sort_tickets",
]

UNSORTED = "UNSORTED"
MOVIE_CODE_RE = re.compile(r"^[A-Z0-9]{1,10}\Z")
TICKET_CODE_RE = re.compile(r"^[A-Z0-9-]{1,30}\Z")
TITLE_MIN = 1
TITLE_MAX = 100


def _require_str(raw: object, what: str) -> str:
    """Return raw if it is a str, otherwise raise TicketSortError (no str() coercion)."""
    if not isinstance(raw, str):
        raise TicketSortError(
            f"invalid {what}: expected text, got {type(raw).__name__} {raw!r}"
        )
    return raw


def normalize_movie_code(raw: str) -> str:
    """Strip, uppercase and validate a movie code (A-Z, 0-9, 1 to 10 characters)."""
    raw = _require_str(raw, "movie code")
    code = raw.strip().upper()
    if not MOVIE_CODE_RE.match(code):
        raise TicketSortError(
            f"invalid movie code {raw!r}: use 1 to 10 letters or digits (A-Z, 0-9), no spaces"
        )
    return code


def normalize_ticket_code(raw: str) -> str:
    """Strip, uppercase and validate a ticket code (A-Z, 0-9, hyphen, 1 to 30 characters)."""
    raw = _require_str(raw, "ticket code")
    code = raw.strip().upper()
    if not TICKET_CODE_RE.match(code):
        raise TicketSortError(
            f"invalid ticket code {raw!r}: use 1 to 30 letters, digits or hyphens (A-Z, 0-9, -)"
        )
    return code


def validate_title(raw: str) -> str:
    """Strip and validate a movie title (1 to 100 characters after stripping)."""
    raw = _require_str(raw, "movie title")
    title = raw.strip()
    if not (TITLE_MIN <= len(title) <= TITLE_MAX):
        raise TicketSortError(
            f"invalid movie title: must be {TITLE_MIN} to {TITLE_MAX} characters, not blank"
        )
    return title


def match_movie_code(ticket_code: str, movie_codes: list[str]) -> str | None:
    """Return the longest movie code that ticket_code starts with, or None if none matches."""
    best: str | None = None
    for code in movie_codes:
        if ticket_code.startswith(code) and (best is None or len(code) > len(best)):
            best = code
    return best


def list_movies(store_path: Path) -> list[dict[str, str]]:
    """Return all movies as {"code", "title"} dicts, sorted by code."""
    store = load_store(store_path)
    return [
        {"code": code, "title": title}
        for code, title in sorted(store["movies"].items())
    ]


def add_movie(store_path: Path, code: str, title: str) -> dict[str, str]:
    """Add a movie. Raises TicketSortError on invalid input or a duplicate code."""
    clean_code = normalize_movie_code(code)
    clean_title = validate_title(title)
    store = load_store(store_path)
    if clean_code in store["movies"]:
        raise TicketSortError(f"movie code {clean_code} already exists")
    store["movies"][clean_code] = clean_title
    save_store(store_path, store)
    return {"code": clean_code, "title": clean_title}


def remove_movie(store_path: Path, code: str) -> dict[str, str]:
    """Remove a movie. Its tickets are kept and become unsorted. Raises if not found."""
    clean_code = normalize_movie_code(code)
    store = load_store(store_path)
    if clean_code not in store["movies"]:
        raise TicketSortError(f"movie {clean_code} not found")
    title = store["movies"].pop(clean_code)
    save_store(store_path, store)
    return {"code": clean_code, "title": title}


def list_tickets(store_path: Path) -> list[str]:
    """Return all ticket codes, sorted."""
    store = load_store(store_path)
    return sorted(store["tickets"])


def add_ticket(store_path: Path, code: str) -> str:
    """Add one ticket. Raises TicketSortError on invalid input or a duplicate."""
    clean_code = normalize_ticket_code(code)
    store = load_store(store_path)
    if clean_code in store["tickets"]:
        raise TicketSortError(f"ticket {clean_code} already exists")
    store["tickets"].append(clean_code)
    save_store(store_path, store)
    return clean_code


def import_tickets(store_path: Path, file_path: Path | str) -> dict[str, Any]:
    """Import ticket codes from a text file (one per line, UTF-8).

    Blank lines are ignored. Invalid lines are skipped and their 1-based line
    numbers are returned. Duplicates (already stored or repeated in the file)
    are skipped and counted.
    """
    path = Path(file_path)
    if not path.is_file():
        raise TicketSortError(f"file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TicketSortError(f"import file is not valid UTF-8: {path}") from exc
    except OSError as exc:
        raise TicketSortError(f"could not read import file {path}: {exc.strerror or exc}") from exc

    store = load_store(store_path)
    known = set(store["tickets"])
    imported = 0
    skipped = 0
    invalid: list[int] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        raw = line.strip()
        if not raw:
            continue
        try:
            code = normalize_ticket_code(raw)
        except TicketSortError:
            invalid.append(line_no)
            continue
        if code in known:
            skipped += 1
            continue
        known.add(code)
        store["tickets"].append(code)
        imported += 1

    if imported:
        save_store(store_path, store)
    return {
        "imported": imported,
        "skipped_duplicates": skipped,
        "invalid_lines": invalid,
    }


def sort_tickets(store_path: Path) -> dict[str, Any]:
    """Group tickets under their longest matching movie code.

    Returns {"groups": [{"code", "title", "tickets"}, ...], "unsorted": [...]}.
    Groups are ordered by movie code; tickets inside each group are sorted.
    """
    store = load_store(store_path)
    movies = store["movies"]
    buckets: dict[str, list[str]] = {code: [] for code in movies}
    unsorted: list[str] = []
    codes = list(movies)
    for ticket in store["tickets"]:
        owner = match_movie_code(ticket.upper(), codes)
        if owner is None:
            unsorted.append(ticket)
        else:
            buckets[owner].append(ticket)

    groups = [
        {
            "code": code,
            "title": movies[code],
            "tickets": sorted(buckets[code]),
        }
        for code in sorted(movies)
    ]
    return {"groups": groups, "unsorted": sorted(unsorted)}
