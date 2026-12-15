"""Local web page and JSON API for ticketsort. Standard library only.

The server listens on 127.0.0.1 only. Every API call goes to a function in
core.py, so the page and the CLI share the same rules and the same store file.
A lock makes each load-change-save run one at a time.

API (all responses are JSON):
  GET  /api/movies          -> {"movies": [{"code", "title"}, ...]}
  GET  /api/tickets         -> {"tickets": [code, ...]}
  GET  /api/sort            -> {"groups": [{"code", "title", "tickets"}, ...], "unsorted": [...]}
  POST /api/movie/add       body {"code", "title"}  -> {"code", "title"}
  POST /api/movie/remove    body {"code"}           -> {"code", "title"}
  POST /api/ticket/add      body {"code"}           -> {"code"}
  POST /api/ticket/import   body {"text"}           -> {"imported", "skipped_duplicates", "invalid_lines"}
Errors: {"error": "<message>"} with status 400 (bad input), 403 (host, origin or
token check failed), 404 (unknown path), 413 (body too large), 500 (unexpected).
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from ticketsort import core
from ticketsort.errors import TicketSortError

DEFAULT_PORT = 8771
HOST = "127.0.0.1"
ALLOWED_HOSTNAMES = frozenset({"127.0.0.1", "localhost"})
MAX_BODY_BYTES = 20 * 1024
MAX_DRAIN_BYTES = 1024 * 1024  # oversized bodies are read up to this much before the 413 reply
DRAIN_CHUNK_BYTES = 64 * 1024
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


# ---------------------------------------------------------------- API functions
# Each takes (store_path, body) and returns JSON-ready data. They only call core.py.

def _text_field(body: dict[str, Any], name: str) -> str:
    """Return body[name] if it is text, otherwise raise a clear user error."""
    value = body.get(name)
    if not isinstance(value, str):
        raise TicketSortError(f"field '{name}' is required and must be text")
    return value


def _api_movies(store_path: Path, body: dict[str, Any]) -> dict[str, Any]:
    return {"movies": core.list_movies(store_path)}


def _api_tickets(store_path: Path, body: dict[str, Any]) -> dict[str, Any]:
    return {"tickets": core.list_tickets(store_path)}


def _api_sort(store_path: Path, body: dict[str, Any]) -> dict[str, Any]:
    return core.sort_tickets(store_path)


def _api_movie_add(store_path: Path, body: dict[str, Any]) -> dict[str, Any]:
    return core.add_movie(store_path, _text_field(body, "code"), _text_field(body, "title"))


def _api_movie_remove(store_path: Path, body: dict[str, Any]) -> dict[str, Any]:
    return core.remove_movie(store_path, _text_field(body, "code"))


def _api_ticket_add(store_path: Path, body: dict[str, Any]) -> dict[str, str]:
    return {"code": core.add_ticket(store_path, _text_field(body, "code"))}


def _api_ticket_import(store_path: Path, body: dict[str, Any]) -> dict[str, Any]:
    text = _text_field(body, "text")
    # core.import_tickets reads a file, so the pasted text goes to a temp file first.
    fd, tmp_name = tempfile.mkstemp(prefix="ticketsort-import-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        return core.import_tickets(store_path, tmp_name)
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass


GET_ROUTES: dict[str, Callable[[Path, dict[str, Any]], Any]] = {
    "/api/movies": _api_movies,
    "/api/tickets": _api_tickets,
    "/api/sort": _api_sort,
}

POST_ROUTES: dict[str, Callable[[Path, dict[str, Any]], Any]] = {
    "/api/movie/add": _api_movie_add,
    "/api/movie/remove": _api_movie_remove,
    "/api/ticket/add": _api_ticket_add,
    "/api/ticket/import": _api_ticket_import,
}


# ---------------------------------------------------------------- server state

def _load_assets(token: str) -> dict[str, tuple[bytes, str]]:
    """Read the page files once at startup and put the page token into index.html.

    Raises TicketSortError if a page file is missing.
    """
    assets: dict[str, tuple[bytes, str]] = {}
    index = _read_static("index.html").replace(
        TOKEN_PLACEHOLDER.encode("ascii"), token.encode("ascii")
    )
    for url_path, (name, content_type) in STATIC_FILES.items():
        data = index if name == "index.html" else _read_static(name)
        assets[url_path] = (data, content_type)
    return assets


def _read_static(name: str) -> bytes:
    path = STATIC_DIR / name
    try:
        return path.read_bytes()
    except OSError as exc:
        raise TicketSortError(f"web page file is missing: {path} ({exc.strerror or exc})") from exc


class _AppState:
    """Shared by all request threads: store path, page token, lock and page files."""

    def __init__(self, store_path: Path, token: str, assets: dict[str, tuple[bytes, str]]) -> None:
        self.store_path = store_path
        self.token = token
        self.lock = threading.Lock()
        self.assets = assets


class _Server(ThreadingHTTPServer):
    # Off on purpose: on Windows SO_REUSEADDR can let a second process take the port.
    allow_reuse_address = False
    daemon_threads = True


def make_server(store_path: Path, port: int = DEFAULT_PORT) -> _Server:
    """Create (but do not start) the server bound to 127.0.0.1:port with a fresh token."""
    token = secrets.token_urlsafe(32)
    assets = _load_assets(token)
    server = _Server((HOST, port), _Handler)
    server.app = _AppState(store_path, token, assets)  # type: ignore[attr-defined]
    return server


def _hostname(netloc: str | None) -> str | None:
    """Return the host name part of a Host header or an Origin netloc (port removed)."""
    if not netloc:
        return None
    try:
        return urlsplit("//" + netloc).hostname
    except ValueError:
        return None


# ---------------------------------------------------------------- request handler

class _Handler(BaseHTTPRequestHandler):
    server_version = "ticketsort"
    sys_version = ""
    protocol_version = "HTTP/1.0"

    @property
    def app(self) -> _AppState:
        return self.server.app  # type: ignore[attr-defined,no-any-return]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return  # keep the terminal quiet; errors are shown on the page

    # -- checks
    def _host_allowed(self) -> bool:
        if _hostname(self.headers.get("Host")) in ALLOWED_HOSTNAMES:
            return True
        self._send_error(403, "requests must use 127.0.0.1 or localhost")
        return False

    def _origin_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        try:
            parts = urlsplit(origin) if origin else None
        except ValueError:
            parts = None
        if parts is not None and parts.scheme == "http" and parts.hostname in ALLOWED_HOSTNAMES:
            return True
        self._send_error(403, "request refused: it did not come from the local ticketsort page")
        return False

    def _token_ok(self) -> bool:
        provided = self.headers.get("X-Token") or ""
        if hmac.compare_digest(provided.encode("utf-8"), self.app.token.encode("utf-8")):
            return True
        self._send_error(403, "page token is missing or wrong; reload the page and try again")
        return False

    # -- HTTP verbs
    def do_GET(self) -> None:
        if not self._host_allowed():
            return
        path = urlsplit(self.path).path
        if path in STATIC_FILES:
            data, content_type = self.app.assets[path]
            self._send(200, content_type, data)
            return
        route = GET_ROUTES.get(path)
        if route is None:
            self._send_error(404, f"no such page or API endpoint: {path}")
            return
        self._run(lambda: route(self.app.store_path, {}))

    def do_POST(self) -> None:
        if not (self._host_allowed() and self._origin_allowed() and self._token_ok()):
            return
        path = urlsplit(self.path).path
        route = POST_ROUTES.get(path)
        if route is None:
            self._send_error(404, f"no such API endpoint: {path}")
            return
        body = self._read_json_body()
        if body is None:
            return  # error already sent
        self._run(lambda: route(self.app.store_path, body))

    # -- helpers
    def _run(self, call: Callable[[], Any]) -> None:
        """Run one API call under the lock and send its result or a clear error."""
        try:
            with self.app.lock:
                result = call()
        except TicketSortError as exc:
            self._send_error(400, str(exc))
            return
        except Exception as exc:  # never show a traceback to the page
            print(f"ticketsort web: unexpected error: {type(exc).__name__}: {exc}", file=sys.stderr)
            self._send_error(500, "unexpected error on the server; check the terminal for details")
            return
        self._send_json(200, result)

    def _read_json_body(self) -> dict[str, Any] | None:
        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except ValueError:
            length = -1
        if length < 0:
            self._send_error(400, "invalid Content-Length header")
            return None
        if length > MAX_BODY_BYTES:
            # Read and throw away the body (bounded) before replying, so the client
            # gets the 413 JSON instead of a connection reset. Then close the socket.
            self._discard_body(min(length, MAX_DRAIN_BYTES))
            self.close_connection = True
            self._send_error(413, "request is too large; the limit is 20 KB")
            return None
        raw = self.rfile.read(length) if length else b""
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_error(400, "request body must be JSON text")
            return None
        if not isinstance(data, dict):
            self._send_error(400, "request body must be a JSON object")
            return None
        return data

    def _discard_body(self, remaining: int) -> None:
        """Read and drop up to `remaining` bytes of the request body, in small chunks."""
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(DRAIN_CHUNK_BYTES, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass  # the client went away; nothing more to read

    def _send_json(self, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, "application/json; charset=utf-8", data, no_store=True)

    def _send_error(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _send(self, status: int, content_type: str, data: bytes, no_store: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        self.send_header("Referrer-Policy", "no-referrer")
        if no_store:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


# ---------------------------------------------------------------- entry point

def run(store_path: Path, port: int = DEFAULT_PORT, open_browser: bool = True) -> int:
    """Start the web page and block until Ctrl+C. Returns the exit code."""
    try:
        server = make_server(store_path, port)
    except OSError as exc:
        print(
            f"error: could not start the web server on port {port}: "
            f"{exc.strerror or exc}. Try another port with --port.",
            file=sys.stderr,
        )
        return 1
    url = f"http://{HOST}:{port}/"
    print(f"ticketsort web page running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # no browser available; the URL is printed above
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        server.server_close()
    return 0
