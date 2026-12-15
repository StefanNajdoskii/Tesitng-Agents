"""Local web page for RecipeBox.

A small JSON API on top of ``core`` and ``storage``, plus a static page.
The server binds to 127.0.0.1 only, checks the Host header, and requires a
random per-start token (``X-Token`` header) on every POST.

Endpoints:
    GET  /api/recipes                      all recipes, sorted by name
    GET  /api/recipe?name=NAME             one recipe
    GET  /api/scale?name=NAME&people=N     a recipe scaled to N people
    GET  /api/shop?spec=NAME[:N]&spec=...  combined shopping list
    POST /api/add     {"name", "servings", "ingredients": [text, ...], "notes"}
    POST /api/delete  {"name"}
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .core import (
    add_recipe,
    delete_recipe,
    find_recipe,
    format_ingredient,
    parse_ingredient,
    parse_people,
    parse_shop_spec,
    scale_recipe,
    shopping_list,
)
from .models import Recipe
from .storage import StorageError, load_recipes, save_recipes

HOST = "127.0.0.1"
DEFAULT_PORT = 8770
MAX_BODY = 20 * 1024
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
TOKEN_PLACEHOLDER = "{{TOKEN}}"


class ApiError(Exception):
    """An error returned to the browser as ``{"error": message}``."""

    def __init__(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- helpers

def recipe_json(recipe: Recipe) -> dict[str, Any]:
    """Recipe as a dict, plus display lines made by ``format_ingredient``."""
    data = recipe.to_dict()
    data["lines"] = [format_ingredient(i) for i in recipe.ingredients]
    return data


def _not_found(name: str) -> ApiError:
    return ApiError(f"recipe '{name}' not found")


def _get_recipe(recipes: list[Recipe], name: str) -> Recipe:
    recipe = find_recipe(recipes, name)
    if recipe is None:
        raise _not_found(name)
    return recipe


def _require_str(body: dict[str, Any], key: str, required: bool = True) -> str:
    value = body.get(key, "")
    if not isinstance(value, str):
        raise ApiError(f"'{key}' must be text")
    if required and not value.strip():
        raise ApiError(f"'{key}' is required")
    return value


def _people(value: Any, what: str) -> int:
    """Accept an int or a numeric string; validated by ``core.parse_people``."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ApiError(f"{what} must be a whole number of at least 1")
    try:
        return parse_people(str(value))
    except ValueError:
        raise ApiError(f"{what} must be a whole number of at least 1 (got '{value}')") from None


def _host_ok(host_header: str | None) -> bool:
    if not host_header:
        return False
    host = host_header.strip().lower()
    name, _, port = host.partition(":")
    if port and not port.isdigit():
        return False
    return name in ALLOWED_HOSTS


def _origin_ok(origin: str | None) -> bool:
    if origin is None:
        return True  # non-browser clients (curl); the token still protects us
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    return parts.scheme == "http" and (parts.hostname or "") in ALLOWED_HOSTS


# ---------------------------------------------------------------- app state

class RecipeApp:
    """Holds the data file path and a lock around load-change-save."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.lock = threading.Lock()
        self.token = secrets.token_urlsafe(32)

    def list_recipes(self) -> dict[str, Any]:
        with self.lock:
            recipes = load_recipes(self.path)
        ordered = sorted(recipes, key=lambda r: r.name.casefold())
        return {"recipes": [recipe_json(r) for r in ordered]}

    def get_recipe(self, name: str) -> dict[str, Any]:
        if not name.strip():
            raise ApiError("'name' is required")
        with self.lock:
            recipes = load_recipes(self.path)
        return {"recipe": recipe_json(_get_recipe(recipes, name))}

    def scale(self, name: str, people_text: str) -> dict[str, Any]:
        if not name.strip():
            raise ApiError("'name' is required")
        people = _people(people_text, "people")
        with self.lock:
            recipes = load_recipes(self.path)
        recipe = _get_recipe(recipes, name)
        scaled = scale_recipe(recipe, people)
        return {
            "name": recipe.name,
            "from_servings": recipe.servings,
            "to_servings": people,
            "recipe": recipe_json(scaled),
        }

    def shop(self, specs: list[str]) -> dict[str, Any]:
        specs = [s for s in specs if s.strip()]
        if not specs:
            raise ApiError("pick at least one recipe for the shopping list")
        parsed = [parse_shop_spec(s) for s in specs]
        with self.lock:
            recipes = load_recipes(self.path)
        items = [(_get_recipe(recipes, name), people) for name, people in parsed]
        lines = shopping_list(items)
        return {
            "recipe_count": len(items),
            "items": [i.to_dict() for i in lines],
            "lines": [format_ingredient(i) for i in lines],
        }

    def add(self, body: dict[str, Any]) -> dict[str, Any]:
        name = _require_str(body, "name")
        notes = _require_str(body, "notes", required=False)
        servings = _people(body.get("servings"), "servings")
        texts = body.get("ingredients")
        if not isinstance(texts, list) or not all(isinstance(t, str) for t in texts):
            raise ApiError("'ingredients' must be a list of text lines")
        texts = [t for t in texts if t.strip()]
        if not texts:
            raise ApiError("at least one ingredient is required")
        ingredients = [parse_ingredient(t) for t in texts]
        recipe = Recipe(name=name, servings=servings, ingredients=ingredients, notes=notes)
        with self.lock:
            recipes = add_recipe(load_recipes(self.path), recipe)
            save_recipes(self.path, recipes)
        return {"recipe": recipe_json(recipes[-1])}

    def delete(self, body: dict[str, Any]) -> dict[str, Any]:
        name = _require_str(body, "name")
        with self.lock:
            recipes = load_recipes(self.path)
            try:
                remaining, removed = delete_recipe(recipes, name)
            except KeyError:
                raise _not_found(name) from None
            save_recipes(self.path, remaining)
        return {"deleted": removed.name}


# ---------------------------------------------------------------- handler

def make_handler(app: RecipeApp) -> type[BaseHTTPRequestHandler]:
    """Build a request handler class bound to ``app``."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "RecipeBox"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass  # keep the console quiet

        # ------------------------------------------------ responses
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, data: dict[str, Any]) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self._send(status, body, "application/json; charset=utf-8")

        def _error(self, status: int, message: str) -> None:
            self._json(status, {"error": message})

        # ------------------------------------------------ dispatch
        def _run(self, func: Any, *args: Any) -> None:
            try:
                result = func(*args)
            except ApiError as exc:
                self._error(exc.status, str(exc))
            except (ValueError, StorageError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))
            except Exception:  # never leak a traceback to the browser
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "unexpected server error")
            else:
                self._json(HTTPStatus.OK, result)

        def do_GET(self) -> None:  # noqa: N802
            if not _host_ok(self.headers.get("Host")):
                self._error(HTTPStatus.FORBIDDEN, "invalid Host header")
                return
            parts = urlsplit(self.path)
            route = parts.path
            query = parse_qs(parts.query, keep_blank_values=True)

            def q(key: str) -> str:
                return query.get(key, [""])[0]

            if route in STATIC_FILES:
                self._static(route)
            elif route == "/api/recipes":
                self._run(app.list_recipes)
            elif route == "/api/recipe":
                self._run(app.get_recipe, q("name"))
            elif route == "/api/scale":
                self._run(app.scale, q("name"), q("people"))
            elif route == "/api/shop":
                self._run(app.shop, query.get("spec", []))
            else:
                self._error(HTTPStatus.NOT_FOUND, "not found")

        def do_HEAD(self) -> None:  # noqa: N802
            self.do_GET()

        def do_POST(self) -> None:  # noqa: N802
            # Read the body (when its size is acceptable) BEFORE any early
            # reply: answering and closing with unread data in the socket
            # makes Windows reset the connection, so the client would never
            # see the 4xx response.
            try:
                length: int | None = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = None
            raw = b""
            if length is not None and 0 < length <= MAX_BODY:
                raw = self.rfile.read(length)
            if length is None or length < 0 or length > MAX_BODY:
                # Body was not read (unknown or too large): don't reuse the
                # connection, and don't hang trying to drain it.
                self.close_connection = True

            if not _host_ok(self.headers.get("Host")):
                self._error(HTTPStatus.FORBIDDEN, "invalid Host header")
                return
            if not _origin_ok(self.headers.get("Origin")):
                self._error(HTTPStatus.FORBIDDEN, "requests from other sites are not allowed")
                return
            token = self.headers.get("X-Token", "")
            if not secrets.compare_digest(token.encode("utf-8"), app.token.encode("utf-8")):
                self._error(HTTPStatus.FORBIDDEN, "missing or invalid token; reload the page")
                return
            if length is None:
                self._error(HTTPStatus.BAD_REQUEST, "invalid Content-Length")
                return
            if length < 0 or length > MAX_BODY:
                self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                            f"request body too large (max {MAX_BODY // 1024} KB)")
                return
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._error(HTTPStatus.BAD_REQUEST, "request body must be valid JSON")
                return
            if not isinstance(body, dict):
                self._error(HTTPStatus.BAD_REQUEST, "request body must be a JSON object")
                return

            route = urlsplit(self.path).path
            if route == "/api/add":
                self._run(app.add, body)
            elif route == "/api/delete":
                self._run(app.delete, body)
            else:
                self._error(HTTPStatus.NOT_FOUND, "not found")

        # ------------------------------------------------ static files
        def _static(self, route: str) -> None:
            filename, content_type = STATIC_FILES[route]
            try:
                data = (STATIC_DIR / filename).read_bytes()
            except OSError:
                self._error(HTTPStatus.NOT_FOUND, "not found")
                return
            if filename == "index.html":
                data = data.replace(TOKEN_PLACEHOLDER.encode(), app.token.encode())
            self._send(HTTPStatus.OK, data, content_type)

    return Handler


# ---------------------------------------------------------------- server

class _Server(ThreadingHTTPServer):
    """ThreadingHTTPServer that refuses to share a busy port.

    The stock class sets SO_REUSEADDR, which on Windows lets a second server
    bind to a port that is already in use. Turn it off on Windows and ask for
    exclusive use of the address instead.
    """

    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self) -> None:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if os.name == "nt" and exclusive is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()


def make_server(path: Path, port: int = DEFAULT_PORT) -> tuple[ThreadingHTTPServer, RecipeApp]:
    """Create (but do not start) the server. Port 0 picks a free port.

    Raises OSError if the port is already in use.
    """
    app = RecipeApp(path)
    server = _Server((HOST, port), make_handler(app))
    return server, app


def run(path: Path, port: int = DEFAULT_PORT, open_browser: bool = True) -> int:
    """Start the server and block until Ctrl+C."""
    server, _app = make_server(path, port)
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"RecipeBox web page: {url}")
    print(f"Data file: {Path(path).resolve()}")
    print("Press Ctrl+C to stop.", flush=True)
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0
