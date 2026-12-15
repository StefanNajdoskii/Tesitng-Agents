"""Tests for the web page and its JSON API (src/ticketsort/web.py).

Each test that needs a server uses the `server` fixture: it starts the real
HTTP server on a free port (port 0 = the OS picks one) in a background thread,
and shuts it down again when the test ends. Store files live in tmp_path.
"""

from __future__ import annotations

import http.client
import json
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from ticketsort import core, web
from ticketsort.errors import TicketSortError

STATIC_DIR = Path(__file__).resolve().parents[1] / "src" / "ticketsort" / "static"
_AUTO = object()  # sentinel: "use the default value"


# ---------------------------------------------------------------- helpers

@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("TICKETSORT_DATA", raising=False)


@pytest.fixture
def data_file(tmp_path) -> Path:
    return tmp_path / "web-data.json"


@pytest.fixture
def server(data_file):
    """Start the web server on a free port in a thread; always shut it down."""
    srv = web.make_server(data_file, port=0)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)


def port_of(srv) -> int:
    return srv.server_address[1]


def request(port, method, path, *, headers=None, body=None, host=_AUTO):
    """Send one raw HTTP request. Returns (status, lower-case headers dict, body bytes).

    Uses http.client with skip_host so tests can send or omit the Host header on purpose.
    """
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        if host is _AUTO:
            host = f"127.0.0.1:{port}"
        if host is not None:
            conn.putheader("Host", host)
        headers = dict(headers or {})
        for name, value in headers.items():
            conn.putheader(name, value)
        has_length = any(name.lower() == "content-length" for name in headers)
        if body is not None and not has_length:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(message_body=body)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data
    finally:
        conn.close()


def get(srv, path, **kwargs):
    return request(port_of(srv), "GET", path, **kwargs)


def post(srv, path, payload=None, *, raw=None, token=_AUTO, origin=_AUTO, host=_AUTO, extra=None):
    """POST JSON with the page token and a local Origin by default."""
    headers = {"Content-Type": "application/json"}
    if token is _AUTO:
        token = srv.app.token
    if token is not None:
        headers["X-Token"] = token
    if origin is _AUTO:
        origin = f"http://127.0.0.1:{port_of(srv)}"
    if origin is not None:
        headers["Origin"] = origin
    headers.update(extra or {})
    if raw is not None:
        body = raw
    else:
        body = json.dumps({} if payload is None else payload).encode("utf-8")
    kwargs = {"headers": headers, "body": body}
    if host is not _AUTO:
        kwargs["host"] = host
    return request(port_of(srv), "POST", path, **kwargs)


def as_json(body: bytes):
    return json.loads(body.decode("utf-8"))


def seed(path: Path) -> None:
    """The sample store from the plan, Feature 3."""
    core.add_movie(path, "AVT", "Avatar")
    core.add_movie(path, "TIT", "Titanic")
    core.add_movie(path, "AV", "Av test")
    for ticket in ["AVT-0002", "AVT-0001", "TIT-0100", "AV-0009", "ZZZ-1"]:
        core.add_ticket(path, ticket)


# ---------------------------------------------------------------- page files

def test_index_page_served_with_token_and_security_headers(server):
    status, headers, body = get(server, "/")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    text = body.decode("utf-8")
    assert "<title>ticketsort</title>" in text
    assert "__TOKEN__" not in text
    assert f'content="{server.app.token}"' in text
    assert headers["content-security-policy"].startswith("default-src 'self'")
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"


def test_index_html_alias_served(server):
    status, headers, body = get(server, "/index.html")
    assert status == 200
    assert b"ticketsort-token" in body


def test_css_and_js_served_with_matching_content_types(server):
    status, headers, body = get(server, "/app.css")
    assert status == 200
    assert headers["content-type"].startswith("text/css")
    assert body == (STATIC_DIR / "app.css").read_bytes()

    status, headers, body = get(server, "/app.js")
    assert status == 200
    assert headers["content-type"].startswith("application/javascript")
    assert body == (STATIC_DIR / "app.js").read_bytes()


def test_index_html_has_no_inline_script(server):
    _, _, body = get(server, "/")
    text = body.decode("utf-8")
    assert "<script src=\"app.js\">" in text
    assert "<script>" not in text


def test_unknown_page_is_404_json_error(server):
    status, headers, body = get(server, "/nope.html")
    assert status == 404
    assert headers["content-type"].startswith("application/json")
    assert "error" in as_json(body)


def test_static_files_are_not_reachable_by_other_paths(server):
    for path in ["/../web.py", "/..%2Fweb.py", "/static/app.js", "/web.py", "/__init__.py"]:
        status, _, _ = get(server, path)
        assert status == 404, path


def test_tokens_differ_between_server_starts(data_file):
    first = web.make_server(data_file, port=0)
    second = web.make_server(data_file, port=0)
    try:
        assert first.app.token != second.app.token
        assert len(first.app.token) >= 40
    finally:
        first.server_close()
        second.server_close()


# ---------------------------------------------------------------- GET API

def test_get_endpoints_on_empty_store_do_not_create_file(server, data_file):
    status, _, body = get(server, "/api/movies")
    assert status == 200 and as_json(body) == {"movies": []}
    status, _, body = get(server, "/api/tickets")
    assert status == 200 and as_json(body) == {"tickets": []}
    status, _, body = get(server, "/api/sort")
    assert status == 200 and as_json(body) == {"groups": [], "unsorted": []}
    assert not data_file.exists()


def test_get_sort_matches_plan_sample(server, data_file):
    seed(data_file)
    status, headers, body = get(server, "/api/sort")
    assert status == 200
    assert headers["cache-control"] == "no-store"
    result = as_json(body)
    assert result == core.sort_tickets(data_file)
    groups = {g["code"]: g for g in result["groups"]}
    assert [g["code"] for g in result["groups"]] == ["AV", "AVT", "TIT"]
    assert groups["AVT"]["tickets"] == ["AVT-0001", "AVT-0002"]
    assert groups["AV"]["tickets"] == ["AV-0009"]
    assert groups["TIT"]["title"] == "Titanic"
    assert result["unsorted"] == ["ZZZ-1"]


def test_get_movies_and_tickets_lists(server, data_file):
    seed(data_file)
    _, _, body = get(server, "/api/movies")
    assert as_json(body) == {
        "movies": [
            {"code": "AV", "title": "Av test"},
            {"code": "AVT", "title": "Avatar"},
            {"code": "TIT", "title": "Titanic"},
        ]
    }
    _, _, body = get(server, "/api/tickets")
    assert as_json(body)["tickets"] == sorted(["AVT-0002", "AVT-0001", "TIT-0100", "AV-0009", "ZZZ-1"])


def test_get_query_string_is_ignored_for_routing(server):
    status, _, body = get(server, "/api/movies?x=1")
    assert status == 200
    assert as_json(body) == {"movies": []}


def test_unknown_api_get_is_404(server):
    status, headers, body = get(server, "/api/nothing")
    assert status == 404
    assert "error" in as_json(body)


def test_get_on_post_only_endpoint_is_404(server):
    status, _, body = get(server, "/api/movie/add")
    assert status == 404
    assert "error" in as_json(body)


# ---------------------------------------------------------------- POST API: movies

def test_movie_add_returns_normalised_movie_and_saves(server, data_file):
    status, headers, body = post(server, "/api/movie/add", {"code": " avt ", "title": " Avatar "})
    assert status == 200
    assert headers["content-type"].startswith("application/json")
    assert as_json(body) == {"code": "AVT", "title": "Avatar"}
    assert core.list_movies(data_file) == [{"code": "AVT", "title": "Avatar"}]


def test_movie_add_duplicate_is_400_with_message(server, data_file):
    post(server, "/api/movie/add", {"code": "AVT", "title": "Avatar"})
    status, _, body = post(server, "/api/movie/add", {"code": "avt", "title": "Again"})
    assert status == 400
    assert "already exists" in as_json(body)["error"]
    assert core.list_movies(data_file) == [{"code": "AVT", "title": "Avatar"}]


@pytest.mark.parametrize("code", ["A V", "ABCDEFGHIJK", "", "AV-T", "ÄVT"])
def test_movie_add_invalid_code_is_400(server, data_file, code):
    status, _, body = post(server, "/api/movie/add", {"code": code, "title": "X"})
    assert status == 400
    assert "movie code" in as_json(body)["error"]
    assert not data_file.exists()


def test_movie_add_ten_character_code_accepted(server):
    status, _, body = post(server, "/api/movie/add", {"code": "ABCDEFGHIJ", "title": "Long"})
    assert status == 200
    assert as_json(body)["code"] == "ABCDEFGHIJ"


@pytest.mark.parametrize("title", ["   ", "", "x" * 101])
def test_movie_add_bad_title_is_400(server, data_file, title):
    status, _, body = post(server, "/api/movie/add", {"code": "TIT", "title": title})
    assert status == 400
    assert "title" in as_json(body)["error"]
    assert not data_file.exists()


def test_movie_add_title_boundary_100_chars_accepted(server):
    status, _, body = post(server, "/api/movie/add", {"code": "TIT", "title": "t" * 100})
    assert status == 200
    assert len(as_json(body)["title"]) == 100


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "Avatar"},
        {"code": "AVT"},
        {"code": 5, "title": "Avatar"},
        {"code": "AVT", "title": None},
        {"code": ["AVT"], "title": "Avatar"},
        {},
    ],
)
def test_movie_add_missing_or_wrong_type_fields_are_400(server, payload):
    status, _, body = post(server, "/api/movie/add", payload)
    assert status == 400
    error = as_json(body)["error"]
    assert error  # a clear sentence, not empty


def test_movie_add_missing_field_message_names_the_field(server):
    status, _, body = post(server, "/api/movie/add", {"code": "AVT"})
    assert status == 400
    assert "'title'" in as_json(body)["error"]


def test_movie_remove_existing_and_unknown(server, data_file):
    seed(data_file)
    status, _, body = post(server, "/api/movie/remove", {"code": "avt"})
    assert status == 200
    assert as_json(body) == {"code": "AVT", "title": "Avatar"}
    assert "AVT" not in [m["code"] for m in core.list_movies(data_file)]

    status, _, body = post(server, "/api/movie/remove", {"code": "ZZZ"})
    assert status == 400
    assert "not found" in as_json(body)["error"]


def test_movie_remove_without_code_is_400(server):
    status, _, body = post(server, "/api/movie/remove", {})
    assert status == 400
    assert "'code'" in as_json(body)["error"]


def test_removed_movie_tickets_become_unsorted_via_api(server, data_file):
    seed(data_file)
    post(server, "/api/movie/remove", {"code": "AVT"})
    _, _, body = get(server, "/api/sort")
    result = as_json(body)
    # "AV" is still a movie code and is a prefix of AVT-0001, so the tickets fall to AV, not UNSORTED.
    groups = {g["code"]: g for g in result["groups"]}
    assert "AVT" not in groups
    assert groups["AV"]["tickets"] == ["AV-0009", "AVT-0001", "AVT-0002"]
    assert result["unsorted"] == ["ZZZ-1"]


# ---------------------------------------------------------------- POST API: tickets

def test_ticket_add_normalises_and_saves(server, data_file):
    status, _, body = post(server, "/api/ticket/add", {"code": " avt-0001 "})
    assert status == 200
    assert as_json(body) == {"code": "AVT-0001"}
    assert core.list_tickets(data_file) == ["AVT-0001"]


def test_ticket_add_duplicate_is_400(server, data_file):
    post(server, "/api/ticket/add", {"code": "AVT-0001"})
    status, _, body = post(server, "/api/ticket/add", {"code": "avt-0001"})
    assert status == 400
    assert "already exists" in as_json(body)["error"]
    assert core.list_tickets(data_file) == ["AVT-0001"]


@pytest.mark.parametrize("code", ["AVT 0001", "AVT_0001", "bad code!", "", "   ", "x" * 31])
def test_ticket_add_invalid_code_is_400(server, data_file, code):
    status, _, body = post(server, "/api/ticket/add", {"code": code})
    assert status == 400
    assert "ticket code" in as_json(body)["error"]
    assert not data_file.exists()


def test_ticket_add_30_char_boundary_accepted(server):
    code = "A" * 29 + "-"
    status, _, body = post(server, "/api/ticket/add", {"code": code})
    assert status == 200
    assert as_json(body)["code"] == code


def test_ticket_add_wrong_type_is_400(server):
    status, _, body = post(server, "/api/ticket/add", {"code": 12})
    assert status == 400
    assert "'code'" in as_json(body)["error"]


def test_ticket_import_returns_counts_and_invalid_line_numbers(server, data_file):
    post(server, "/api/ticket/add", {"code": "AVT-0002"})
    text = "AVT-0002\n\nAVT-0003\nAVT-0003\nbad code!\nAVT-0004\r\n"
    status, _, body = post(server, "/api/ticket/import", {"text": text})
    assert status == 200
    assert as_json(body) == {"imported": 2, "skipped_duplicates": 2, "invalid_lines": [5]}
    assert core.list_tickets(data_file) == ["AVT-0002", "AVT-0003", "AVT-0004"]


def test_ticket_import_empty_text_imports_nothing(server, data_file):
    status, _, body = post(server, "/api/ticket/import", {"text": ""})
    assert status == 200
    assert as_json(body) == {"imported": 0, "skipped_duplicates": 0, "invalid_lines": []}
    assert not data_file.exists()


def test_ticket_import_missing_or_wrong_type_text_is_400(server):
    status, _, body = post(server, "/api/ticket/import", {})
    assert status == 400
    assert "'text'" in as_json(body)["error"]
    status, _, body = post(server, "/api/ticket/import", {"text": ["AVT-0001"]})
    assert status == 400


def test_ticket_import_temp_file_is_removed(server, monkeypatch, tmp_path):
    import tempfile as _tempfile

    seen: list[str] = []
    real_mkstemp = _tempfile.mkstemp

    def spy(*args, **kwargs):
        fd, name = real_mkstemp(*args, **kwargs)
        seen.append(name)
        return fd, name

    monkeypatch.setattr(web.tempfile, "mkstemp", spy)
    status, _, _ = post(server, "/api/ticket/import", {"text": "AVT-0001\n"})
    assert status == 200
    assert seen, "the import should go through a temp file"
    assert not Path(seen[0]).exists()


def test_ticket_import_large_text_within_limit(server, data_file):
    # About 16 KB of JSON: 1000 codes of 11 characters each (with newline).
    text = "\n".join(f"AVT-{i:06d}" for i in range(1000))
    status, _, body = post(server, "/api/ticket/import", {"text": text})
    assert status == 200
    assert as_json(body)["imported"] == 1000
    assert len(core.list_tickets(data_file)) == 1000


# ---------------------------------------------------------------- request body checks

def test_body_at_exact_limit_is_accepted(server):
    empty_len = len(json.dumps({"text": ""}).encode("utf-8"))
    size = web.MAX_BODY_BYTES
    text = "A" * (size - empty_len)  # one long invalid line, so nothing is imported
    raw = json.dumps({"text": text}).encode("utf-8")
    assert len(raw) == size
    status, _, body = post(server, "/api/ticket/import", raw=raw)
    assert status == 200
    assert as_json(body)["invalid_lines"] == [1]


def test_body_over_limit_is_413(server, data_file):
    raw = json.dumps({"text": "A" * (web.MAX_BODY_BYTES + 1)}).encode("utf-8")
    status, _, body = post(server, "/api/ticket/import", raw=raw)
    assert status == 413
    assert "too large" in as_json(body)["error"]
    assert not data_file.exists()


@pytest.mark.parametrize(
    "size",
    [
        1024 * 1024,              # exactly 1 MB (reviewer regression case)
        1024 * 1024 + 4096,       # a little over 1 MB, past the server's drain cap
        3 * 1024 * 1024,          # 3 MB
    ],
)
def test_regression_1mb_post_gets_413_json_not_reset(data_file, size):
    """Reviewer regression: a ~1 MB POST to /api/ticket/import must get HTTP 413 with a
    JSON error, not a connection reset. Uses its own server on a free port (port 0)."""
    srv = web.make_server(data_file, port=0)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        raw = json.dumps({"text": "A" * (size - len(b'{"text": ""}'))}).encode("utf-8")
        status, headers, body = post(srv, "/api/ticket/import", raw=raw)
        assert status == 413
        assert headers["content-type"].startswith("application/json")
        assert "too large" in as_json(body)["error"]
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)
    assert not data_file.exists()


def test_page_size_check_matches_server_limit():
    """The page refuses big imports before sending them. Check (static text, no browser)
    that its limit is the same 20 KB as the server's and that it measures the whole JSON body."""
    js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert web.MAX_BODY_BYTES == 20 * 1024
    assert "var MAX_IMPORT_BYTES = 20 * 1024;" in js
    assert "file.size > MAX_IMPORT_BYTES" in js
    assert "var bodySize = new Blob([JSON.stringify({ text: text })]).size;" in js
    assert "bodySize > MAX_IMPORT_BYTES" in js


@pytest.mark.parametrize(
    "raw",
    [b"{not json", b"", b"null", b"[]", b'"AVT"', b"42", b"\xff\xfe\x00bad"],
)
def test_bad_body_on_movie_add_is_400(server, data_file, raw):
    status, headers, body = post(server, "/api/movie/add", raw=raw)
    assert status == 400, raw
    assert as_json(body)["error"]
    assert headers["content-type"].startswith("application/json")
    assert not data_file.exists()


def test_non_object_json_message(server):
    status, _, body = post(server, "/api/movie/add", raw=b"[1, 2]")
    assert status == 400
    assert "must be a JSON object" in as_json(body)["error"]


def test_invalid_json_message(server):
    status, _, body = post(server, "/api/movie/add", raw=b"{oops")
    assert status == 400
    assert "must be JSON text" in as_json(body)["error"]


def test_invalid_content_length_is_400(server, data_file):
    token = server.app.token
    status, _, body = request(
        port_of(server),
        "POST",
        "/api/ticket/add",
        headers={
            "Content-Type": "application/json",
            "Content-Length": "abc",
            "X-Token": token,
            "Origin": f"http://127.0.0.1:{port_of(server)}",
        },
        body=b"",
    )
    assert status == 400
    assert "Content-Length" in as_json(body)["error"]
    assert not data_file.exists()


def test_negative_content_length_is_400(server):
    token = server.app.token
    status, _, body = request(
        port_of(server),
        "POST",
        "/api/ticket/add",
        headers={
            "Content-Type": "application/json",
            "Content-Length": "-5",
            "X-Token": token,
            "Origin": f"http://127.0.0.1:{port_of(server)}",
        },
        body=b"",
    )
    assert status == 400


def test_empty_post_body_is_treated_as_empty_object(server):
    status, _, body = post(server, "/api/ticket/add", raw=b"")
    assert status == 400
    assert "'code'" in as_json(body)["error"]


# ---------------------------------------------------------------- security checks

def test_post_with_wrong_token_is_403_and_changes_nothing(server, data_file):
    status, _, body = post(server, "/api/movie/add", {"code": "AVT", "title": "Avatar"}, token="wrong")
    assert status == 403
    assert "token" in as_json(body)["error"]
    assert not data_file.exists()


def test_post_without_token_is_403(server, data_file):
    status, _, body = post(server, "/api/ticket/add", {"code": "AVT-0001"}, token=None)
    assert status == 403
    assert not data_file.exists()


def test_post_with_empty_token_is_403(server, data_file):
    status, _, _ = post(server, "/api/ticket/add", {"code": "AVT-0001"}, token="")
    assert status == 403
    assert not data_file.exists()


def test_post_with_token_from_other_server_is_403(server, data_file):
    other = web.make_server(data_file, port=0)
    try:
        status, _, _ = post(server, "/api/ticket/add", {"code": "AVT-0001"}, token=other.app.token)
        assert status == 403
    finally:
        other.server_close()
    assert not data_file.exists()


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.example",
        "http://evil.example:8771",
        "http://localhost.evil.example",
        "https://127.0.0.1",
        "null",
        "file:///C:/x.html",
        "http://192.168.1.10",
    ],
)
def test_post_with_foreign_origin_is_403(server, data_file, origin):
    status, _, body = post(server, "/api/movie/add", {"code": "AVT", "title": "Avatar"}, origin=origin)
    assert status == 403
    assert "local ticketsort page" in as_json(body)["error"]
    assert not data_file.exists()


def test_post_without_origin_is_403(server, data_file):
    status, _, _ = post(server, "/api/ticket/add", {"code": "AVT-0001"}, origin=None)
    assert status == 403
    assert not data_file.exists()


def test_post_with_localhost_origin_is_allowed(server, data_file):
    status, _, _ = post(
        server, "/api/ticket/add", {"code": "AVT-0001"},
        origin=f"http://localhost:{port_of(server)}",
    )
    assert status == 200
    assert core.list_tickets(data_file) == ["AVT-0001"]


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8771", "192.168.1.10:8771", "[::1]:8771"])
def test_foreign_host_header_is_403_on_get(server, host):
    status, _, body = get(server, "/api/movies", host=host)
    assert status == 403
    assert "127.0.0.1 or localhost" in as_json(body)["error"]


def test_foreign_host_header_is_403_on_get_page(server):
    status, _, _ = get(server, "/", host="attacker.example:8771")
    assert status == 403


def test_foreign_host_header_is_403_on_post(server, data_file):
    status, _, _ = post(server, "/api/ticket/add", {"code": "AVT-0001"}, host="evil.example:8771")
    assert status == 403
    assert not data_file.exists()


def test_missing_host_header_is_403(server):
    status, _, _ = get(server, "/api/movies", host=None)
    assert status == 403


def test_localhost_host_header_is_allowed_on_get(server):
    status, _, body = get(server, "/api/movies", host=f"localhost:{port_of(server)}")
    assert status == 200
    assert as_json(body) == {"movies": []}


def test_refused_requests_do_not_change_store(server, data_file):
    seed(data_file)
    before = data_file.read_bytes()
    post(server, "/api/movie/remove", {"code": "AVT"}, token="bad")
    post(server, "/api/movie/remove", {"code": "AVT"}, origin="http://evil.example")
    post(server, "/api/movie/remove", {"code": "AVT"}, host="evil.example")
    post(server, "/api/movie/remove", {"code": "AVT"}, token=None)
    assert data_file.read_bytes() == before


def test_unknown_post_path_with_good_token_is_404(server):
    status, _, body = post(server, "/api/movie/delete-all", {})
    assert status == 404
    assert "error" in as_json(body)


def test_unknown_post_path_with_bad_token_is_403(server):
    status, _, _ = post(server, "/api/movie/delete-all", {}, token="bad")
    assert status == 403


def test_path_traversal_on_post_is_404(server):
    status, _, _ = post(server, "/../../api/movie/add", {"code": "AVT", "title": "A"})
    assert status == 404


@pytest.mark.parametrize("method", ["PUT", "DELETE", "PATCH"])
def test_other_methods_do_not_change_store(server, data_file, method):
    seed(data_file)
    before = data_file.read_bytes()
    status, _, _ = request(port_of(server), method, "/api/movie/remove", headers={}, body=b"{}")
    assert status >= 400
    assert data_file.read_bytes() == before


# ---------------------------------------------------------------- store file problems

def test_corrupt_store_gives_400_with_message_and_file_untouched(server, data_file):
    data_file.write_text("{this is not json", encoding="utf-8")
    original = data_file.read_bytes()
    status, headers, body = get(server, "/api/movies")
    assert status == 400
    assert "corrupt" in as_json(body)["error"]
    assert headers["content-type"].startswith("application/json")
    status, _, body = post(server, "/api/ticket/add", {"code": "AVT-0001"})
    assert status == 400
    assert "corrupt" in as_json(body)["error"]
    assert data_file.read_bytes() == original


def test_wrong_shape_store_gives_400(server, data_file):
    data_file.write_text(json.dumps({"movies": [], "tickets": []}), encoding="utf-8")
    status, _, body = get(server, "/api/sort")
    assert status == 400
    assert "corrupt" in as_json(body)["error"]


def test_missing_store_file_then_write_creates_it(server, data_file):
    assert not data_file.exists()
    status, _, _ = post(server, "/api/movie/add", {"code": "AVT", "title": "Avatar"})
    assert status == 200
    assert data_file.exists()
    saved = json.loads(data_file.read_text(encoding="utf-8"))
    assert saved == {"movies": {"AVT": "Avatar"}, "tickets": []}


def test_unexpected_error_gives_500_without_traceback(server, monkeypatch, capsys):
    def boom(store_path):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(core, "list_movies", boom)
    status, _, body = get(server, "/api/movies")
    assert status == 500
    text = body.decode("utf-8")
    assert "unexpected error" in text
    assert "secret internal detail" not in text
    assert "Traceback" not in text


# ---------------------------------------------------------------- concurrency and size

def test_concurrent_ticket_adds_are_all_saved(server, data_file):
    codes = [f"CON-{i:04d}" for i in range(40)]
    port = port_of(server)
    token = server.app.token

    def add(code):
        status, _, body = request(
            port, "POST", "/api/ticket/add",
            headers={
                "Content-Type": "application/json",
                "X-Token": token,
                "Origin": f"http://127.0.0.1:{port}",
            },
            body=json.dumps({"code": code}).encode("utf-8"),
        )
        return status, body.decode("utf-8")

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(add, codes))
    failures = [(code, status, text) for code, (status, text) in zip(codes, results) if status != 200]
    assert not failures, f"{len(failures)} of {len(codes)} concurrent adds failed, first: {failures[0]}"
    assert core.list_tickets(data_file) == sorted(codes)


def test_big_store_sort_over_http(server, data_file, tmp_path):
    # Seed 2000 tickets with a single import (one save), then sort them over HTTP.
    core.add_movie(data_file, "BIG", "Big movie")
    core.add_movie(data_file, "SMALL", "Small")
    codes_file = tmp_path / "codes.txt"
    codes_file.write_text("\n".join(f"BIG-{i:05d}" for i in range(2000)), encoding="utf-8")
    assert core.import_tickets(data_file, codes_file)["imported"] == 2000
    status, _, body = get(server, "/api/sort")
    assert status == 200
    result = as_json(body)
    assert [g["code"] for g in result["groups"]] == ["BIG", "SMALL"]
    assert len(result["groups"][0]["tickets"]) == 2000
    assert result["groups"][0]["tickets"][0] == "BIG-00000"
    assert result["groups"][1]["tickets"] == []
    assert result["unsorted"] == []


def test_repeated_store_writes_all_succeed(data_file):
    """2000 single-ticket saves in a row (no server). Checks that save_store does not
    fail with a Windows file-lock error (os.replace) during a long run of writes."""
    core.add_movie(data_file, "BIG", "Big movie")
    for i in range(2000):
        core.add_ticket(data_file, f"BIG-{i:05d}")
    assert len(core.list_tickets(data_file)) == 2000


def test_unicode_title_round_trips(server, data_file):
    status, _, body = post(server, "/api/movie/add", {"code": "KINO", "title": "Čarobna šuma"})
    assert status == 200
    assert as_json(body)["title"] == "Čarobna šuma"
    _, _, body = get(server, "/api/movies")
    assert as_json(body)["movies"][0]["title"] == "Čarobna šuma"


# ---------------------------------------------------------------- server construction

def test_make_server_fails_when_port_is_taken(data_file):
    busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        with pytest.raises(OSError):
            web.make_server(data_file, port=port)
    finally:
        busy.close()


def test_make_server_fails_cleanly_when_page_file_missing(data_file, monkeypatch, tmp_path):
    empty_dir = tmp_path / "no-static"
    empty_dir.mkdir()
    monkeypatch.setattr(web, "STATIC_DIR", empty_dir)
    with pytest.raises(TicketSortError, match="web page file is missing"):
        web.make_server(data_file, port=0)


def test_hostname_helper():
    assert web._hostname("127.0.0.1:8771") == "127.0.0.1"
    assert web._hostname("LOCALHOST:1") == "localhost"
    assert web._hostname(None) is None
    assert web._hostname("") is None
    assert web._hostname("[::1]:8771") == "::1"
