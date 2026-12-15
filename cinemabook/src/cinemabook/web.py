"""Local web page and JSON API for cinemabook. Standard library only.

The server listens on 127.0.0.1 only. Every API call goes to a function in
core.py (and money.py for price parsing), so the page and the CLI share the
same rules and the same SQLite file. A lock makes each change run one at a time.

API (all responses are JSON):
  GET  /api/movies                       -> {"movies": [{"id", "title"}, ...]}
  GET  /api/screenings[?movie=ID]        -> {"screenings": [... with "capacity", "free"]}
  GET  /api/seats?screening=ID           -> core.seat_map(...)
  GET  /api/bookings?screening=ID        -> {"bookings": [...]}
  GET  /api/report?screening=ID          -> core.screening_report(...)
  POST /api/movie/add       {"title"}                                  -> {"id", "title"}
  POST /api/screening/add   {"movie_id", "date", "time", "rows", "seats_per_row",
                             "adult"?, "child"?, "student"? (price text like "12.50")}
                                                                       -> screening dict
  POST /api/book            {"screening_id", "customer_name",
                             "seats": [{"seat": "A1", "type": "child"}, ...]}
                                                                       -> booking dict
  POST /api/cancel          {"booking_id"}  -> {"id", "screening_id", "seats_freed", "refund_cents"}
Errors: {"error": "<message>"} with status 400 (bad input or not found),
403 (host, origin or token check failed), 404 (unknown path), 413 (body too
large), 500 (unexpected).
"""

from __future__ import annotations

import hmac
import json
import secrets
import socket
import sqlite3
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from cinemabook import core
from cinemabook.errors import CinemaError, ValidationError
from cinemabook.money import parse_money

DEFAULT_PORT = 8772
HOST = "127.0.0.1"
ALLOWED_HOSTNAMES = frozenset({"127.0.0.1", "localhost"})
MAX_BODY_BYTES = 20 * 1024
MAX_DRAIN_BYTES = 1024 * 1024  # an over-limit body is read and dropped up to this size
TOKEN_PLACEHOLDER = "__TOKEN__"
STATIC_DIR = Path(__file__).resolve().parent / "static"

# URL path -> (file name in static/, content type)
STATIC_FILES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

Query = dict[str, str]
Body = dict[str, Any]


class ApiError(Exception):
    """An error with an HTTP status, sent to the page as {"error": message}."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# ---------------------------------------------------------------- input helpers

def _query_id(query: Query, name: str) -> int:
    """Return query[name] as an int, or raise a clear 400 error."""
    raw = query.get(name, "").strip()
    if not raw:
        raise ApiError(400, f"Query parameter '{name}' is required")
    try:
        return int(raw)
    except ValueError:
        raise ApiError(400, f"Query parameter '{name}' must be a whole number") from None


def _price_field(body: Body, name: str) -> dict[str, int]:
    """Parse an optional price (text or number) with money.parse_money."""
    value = body.get(name)
    if value is None or (isinstance(value, str) and not value.strip()):
        return {}
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValidationError(f"{name.capitalize()} price must be a number like 12.50")
    return {f"price_{name}": parse_money(str(value))}


# ---------------------------------------------------------------- API functions
# GET handlers take (db_path, query); POST handlers take (db_path, body).

def _api_movies(db: Path, query: Query) -> Any:
    return {"movies": core.list_movies(db)}


def _api_screenings(db: Path, query: Query) -> Any:
    movie = _query_id(query, "movie") if query.get("movie", "").strip() else None
    return {"screenings": core.list_screenings(db, movie)}


def _api_seats(db: Path, query: Query) -> Any:
    return core.seat_map(db, _query_id(query, "screening"))


def _api_bookings(db: Path, query: Query) -> Any:
    return {"bookings": core.list_bookings(db, _query_id(query, "screening"))}


def _api_report(db: Path, query: Query) -> Any:
    return core.screening_report(db, _query_id(query, "screening"))


def _api_movie_add(db: Path, body: Body) -> Any:
    return core.add_movie(db, body.get("title"))


def _api_screening_add(db: Path, body: Body) -> Any:
    prices: dict[str, int] = {}
    for kind in ("adult", "child", "student"):
        prices.update(_price_field(body, kind))
    return core.add_screening(
        db,
        body.get("movie_id"),
        body.get("date"),
        body.get("time"),
        body.get("rows"),
        body.get("seats_per_row"),
        **prices,
    )


def _api_book(db: Path, body: Body) -> Any:
    return core.book_seats(
        db, body.get("screening_id"), body.get("customer_name"), body.get("seats")
    )


def _api_cancel(db: Path, body: Body) -> Any:
    return core.cancel_booking(db, body.get("booking_id"))


GET_ROUTES: dict[str, Callable[[Path, Query], Any]] = {
    "/api/movies": _api_movies,
    "/api/screenings": _api_screenings,
    "/api/seats": _api_seats,
    "/api/bookings": _api_bookings,
    "/api/report": _api_report,
}

POST_ROUTES: dict[str, Callable[[Path, Body], Any]] = {
    "/api/movie/add": _api_movie_add,
    "/api/screening/add": _api_screening_add,
    "/api/book": _api_book,
    "/api/cancel": _api_cancel,
}


# ---------------------------------------------------------------- server

class CinemaServer(ThreadingHTTPServer):
    """HTTP server that carries the db path, the token and a write lock."""

    daemon_threads = True
    # HTTPServer turns SO_REUSEADDR on; on Windows that lets a second server
    # bind a busy port. Keep it off so a busy port raises OSError.
    allow_reuse_address = False

    def server_bind(self) -> None:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusive is not None:
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
            except OSError:
                pass
        super().server_bind()

    def __init__(self, address: tuple[str, int], db_path: Path) -> None:
        super().__init__(address, Handler)
        self.db_path = Path(db_path)
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()


def _hostname(value: str) -> str:
    """Return the lowercase host name of a Host header value (port removed)."""
    try:
        return (urlsplit("//" + value.strip()).hostname or "").lower()
    except ValueError:
        return ""


class Handler(BaseHTTPRequestHandler):
    """Serves the static page and the JSON API."""

    server: CinemaServer
    server_version = "cinemabook"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Keep the console quiet."""

    # -- responses

    def _send(self, status: int, data: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, data, "application/json; charset=utf-8")

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    # -- checks

    def _host_ok(self) -> bool:
        return _hostname(self.headers.get("Host", "")) in ALLOWED_HOSTNAMES

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        try:
            parts = urlsplit(origin)
        except ValueError:
            return False
        return parts.scheme == "http" and (parts.hostname or "").lower() in ALLOWED_HOSTNAMES

    def _token_ok(self) -> bool:
        sent = self.headers.get("X-Token", "")
        return hmac.compare_digest(sent.encode("utf-8"), self.server.token.encode("utf-8"))

    # -- handlers

    def do_GET(self) -> None:  # noqa: N802
        try:
            if not self._host_ok():
                raise ApiError(403, "Host not allowed")
            parts = urlsplit(self.path)
            path = parts.path
            if path in STATIC_FILES:
                self._serve_static(path)
                return
            route = GET_ROUTES.get(path)
            if route is None:
                raise ApiError(404, f"Not found: {path}")
            query = {k: v[0] for k, v in parse_qs(parts.query).items()}
            self._send_json(200, self._call(route, query))
        except ApiError as exc:
            self._send_error_json(exc.status, exc.message)
        except Exception:  # never leak a traceback
            self._send_error_json(500, "Unexpected server error")

    def do_POST(self) -> None:  # noqa: N802
        try:
            # Read (or drain) the body before any reply: answering first and
            # closing with unread data makes Windows reset the connection, so
            # the client would never see the error status.
            raw = self._read_body()
            if not self._host_ok():
                raise ApiError(403, "Host not allowed")
            if not self._origin_ok():
                raise ApiError(403, "Origin not allowed")
            if not self._token_ok():
                raise ApiError(403, "Missing or wrong token; reload the page")
            path = urlsplit(self.path).path
            route = POST_ROUTES.get(path)
            if route is None:
                raise ApiError(404, f"Not found: {path}")
            body = self._parse_json(raw)
            with self.server.lock:
                result = self._call(route, body)
            self._send_json(200, result)
        except ApiError as exc:
            if exc.status == 413:
                self.close_connection = True
            self._send_error_json(exc.status, exc.message)
        except Exception:
            self._send_error_json(500, "Unexpected server error")

    def _call(self, route: Callable[[Path, Any], Any], arg: Any) -> Any:
        """Run an API function and turn app errors into 400 responses."""
        try:
            return route(self.server.db_path, arg)
        except CinemaError as exc:
            raise ApiError(400, str(exc)) from None
        except sqlite3.Error as exc:
            raise ApiError(400, f"Database problem: {exc}") from None

    def _read_body(self) -> bytes:
        """Read the request body (at most MAX_BODY_BYTES).

        A body over the limit is drained (up to MAX_DRAIN_BYTES) and thrown
        away, then a 413 is raised and the connection is closed, so the client
        still receives the error instead of a connection reset.
        """
        raw_length = self.headers.get("Content-Length", "0") or "0"
        try:
            length = int(raw_length)
        except ValueError:
            self.close_connection = True
            raise ApiError(400, "Invalid Content-Length") from None
        if length < 0:
            self.close_connection = True
            raise ApiError(400, "Invalid Content-Length")
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            self._drain(min(length, MAX_DRAIN_BYTES))
            raise ApiError(413, f"Request too large (limit {MAX_BODY_BYTES // 1024} KB)")
        return self.rfile.read(length) if length else b""

    def _drain(self, length: int) -> None:
        """Read and discard up to `length` bytes of the request body."""
        remaining = length
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 64 * 1024))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass

    @staticmethod
    def _parse_json(data: bytes) -> Body:
        if not data.strip():
            return {}
        try:
            body = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "Request body must be valid JSON") from None
        if not isinstance(body, dict):
            raise ApiError(400, "Request body must be a JSON object")
        return body

    def _serve_static(self, path: str) -> None:
        name, content_type = STATIC_FILES[path]
        try:
            data = (STATIC_DIR / name).read_bytes()
        except OSError:
            raise ApiError(404, f"Missing file: {name}") from None
        if name == "index.html":
            data = data.replace(TOKEN_PLACEHOLDER.encode(), self.server.token.encode())
        self._send(200, data, content_type)


def make_server(db_path: Path, port: int = DEFAULT_PORT) -> CinemaServer:
    """Create (but do not start) the server bound to 127.0.0.1:port."""
    return CinemaServer((HOST, port), db_path)


def run(db_path: Path, port: int = DEFAULT_PORT, open_browser: bool = True) -> int:
    """Start the server and serve until Ctrl+C. Returns 0.

    Raises OSError with a clear message if the port cannot be used.
    """
    try:
        server = make_server(db_path, port)
    except OSError as exc:
        raise OSError(f"cannot start server on {HOST}:{port}: {exc}") from None
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"cinemabook web page running at {url} (database: {db_path})")
    print("Press Ctrl+C to stop.")
    sys.stdout.flush()
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0
