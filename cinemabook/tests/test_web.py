"""Web page / JSON API tests (Plan section "Web page").

Each test starts a real server on a free port (port 0) in a background thread
and shuts it down in fixture teardown, so nothing is left running.
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from cinemabook import cli, core, web

SRC = str(Path(__file__).resolve().parents[1] / "src")


# ---------------------------------------------------------------- helpers

class Client:
    def __init__(self, server: web.CinemaServer) -> None:
        self.server = server
        self.port = server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.token = server.token

    def request(self, method, path, body=None, *, token=True, headers=None, raw=None):
        """Return (status, headers, parsed JSON or text)."""
        hdrs = {}
        data = None
        if raw is not None:
            data = raw
            hdrs["Content-Type"] = "application/json"
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        elif method == "POST":
            data = b""
        if method == "POST" and token is True:
            hdrs["X-Token"] = self.token
        elif isinstance(token, str):
            hdrs["X-Token"] = token
        hdrs.update(headers or {})
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                status, rh, payload = resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as exc:
            status, rh, payload = exc.code, exc.headers, exc.read()
            exc.close()
        text = payload.decode("utf-8")
        assert "Traceback" not in text
        if "application/json" in (rh.get("Content-Type") or ""):
            return status, rh, json.loads(text)
        return status, rh, text

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, body, **kw)


@pytest.fixture
def client(db):
    server = web.make_server(db, 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield Client(server)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


@pytest.fixture
def dune(client):
    """Movie 1 Dune + screening 1 (5x8, default prices), created via the API."""
    assert client.post("/api/movie/add", {"title": "Dune"})[0] == 200
    s, _, _ = client.post("/api/screening/add", {
        "movie_id": 1, "date": "2026-12-20", "time": "19:30", "rows": 5, "seats_per_row": 8})
    assert s == 200
    return client


ANA = {"screening_id": 1, "customer_name": "Ana Petrova", "seats": [
    {"seat": "A1"}, {"seat": "a2", "type": "child"}, {"seat": "A3", "type": "student"}]}


def booked(client, seat):
    _, _, data = client.get("/api/seats?screening=1")
    for row in data["rows"]:
        for s in row["seats"]:
            if s["seat"] == seat:
                return s["booked"]
    raise AssertionError(f"seat {seat} not in map")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- W1 static page

def test_index_has_token(client):
    status, headers, text = client.get("/")
    assert status == 200
    assert headers["Content-Type"].startswith("text/html")
    m = re.search(r'name="api-token"\s+content="([^"]+)"', text)
    assert m, "api-token meta tag missing"
    assert m.group(1) != "__TOKEN__"
    assert m.group(1) == client.token
    assert "__TOKEN__" not in text


def test_static_assets(client):
    for path, ctype in (("/app.css", "text/css"), ("/app.js", "javascript"), ("/index.html", "text/html")):
        status, headers, text = client.get(path)
        assert status == 200, path
        assert ctype in headers["Content-Type"]
        assert text


def test_security_headers(client):
    _, headers, _ = client.get("/")
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_token_differs_per_server(db):
    a = web.make_server(db, 0)
    b = web.make_server(db, 0)
    try:
        assert a.token != b.token and len(a.token) >= 20
    finally:
        a.server_close()
        b.server_close()


def test_binds_localhost_only(client):
    assert client.server.server_address[0] == "127.0.0.1"


# ---------------------------------------------------------------- W2 / W3 movies

def test_movie_add_and_list(client):
    assert client.post("/api/movie/add", {"title": "Dune"})[::2] == (200, {"id": 1, "title": "Dune"})
    status, _, data = client.post("/api/movie/add", {"title": "dune"})
    assert status == 400 and "already exists" in data["error"]
    status, _, data = client.post("/api/movie/add", {"title": "  "})
    assert status == 400 and "error" in data
    assert client.get("/api/movies")[::2] == (200, {"movies": [{"id": 1, "title": "Dune"}]})


def test_movie_add_bad_types(client):
    for body in ({}, {"title": None}, {"title": 5}, {"title": "x" * 101}, {"title": ["Dune"]}):
        status, _, data = client.post("/api/movie/add", body)
        assert status == 400, body
        assert data["error"]
    assert client.get("/api/movies")[2] == {"movies": []}


def test_movie_unicode(client):
    status, _, data = client.post("/api/movie/add", {"title": "Amélie <b>&</b>"})
    assert status == 200 and data["title"] == "Amélie <b>&</b>"


# ---------------------------------------------------------------- W4 / W5 screenings

def test_screening_add_defaults_and_custom(client):
    client.post("/api/movie/add", {"title": "Dune"})
    base = {"movie_id": 1, "date": "2026-12-20", "time": "19:30", "rows": 5, "seats_per_row": 8}
    status, _, data = client.post("/api/screening/add", base)
    assert status == 200
    assert (data["price_adult"], data["price_child"], data["price_student"]) == (1000, 600, 800)
    assert data["title"] == "Dune" and data["id"] == 1
    status, _, data = client.post("/api/screening/add", {**base, "adult": "12.50", "child": "7", "student": "9.5"})
    assert status == 200
    assert (data["price_adult"], data["price_child"], data["price_student"]) == (1250, 700, 950)
    status, _, data = client.post("/api/screening/add", {**base, "adult": "", "child": "  "})
    assert status == 200
    assert (data["price_adult"], data["price_child"]) == (1000, 600)


@pytest.mark.parametrize("change, msg", [
    ({"movie_id": 99}, "not found"),
    ({"date": "2026-02-30"}, ""),
    ({"date": "20-12-2026"}, ""),
    ({"time": "25:00"}, ""),
    ({"time": "7pm"}, ""),
    ({"rows": 27}, ""),
    ({"rows": 0}, ""),
    ({"seats_per_row": 0}, ""),
    ({"seats_per_row": 51}, ""),
    ({"adult": "abc"}, ""),
    ({"adult": "10.505"}, ""),
    ({"adult": "-1"}, ""),
    ({"child": "10000"}, ""),
    ({"student": True}, ""),
    ({"adult": [1]}, ""),
    ({"rows": "5"}, ""),
    ({"movie_id": "1"}, ""),
    ({"rows": None}, ""),
    ({"date": None}, ""),
    ({"rows": 5.5}, ""),
])
def test_screening_add_bad_input(client, change, msg):
    client.post("/api/movie/add", {"title": "Dune"})
    base = {"movie_id": 1, "date": "2026-12-20", "time": "19:30", "rows": 5, "seats_per_row": 8}
    status, _, data = client.post("/api/screening/add", {**base, **change})
    assert status == 400, data
    assert data["error"] and msg in data["error"]
    assert client.get("/api/screenings")[2] == {"screenings": []}


# ---------------------------------------------------------------- W6 / W7 list + seats

def test_screenings_list_and_filter(dune):
    status, _, data = dune.get("/api/screenings")
    assert status == 200
    [s] = data["screenings"]
    assert s["capacity"] == 40 and s["free"] == 40 and s["id"] == 1
    assert dune.get("/api/screenings?movie=1")[2]["screenings"][0]["id"] == 1
    status, _, data = dune.get("/api/screenings?movie=99")
    assert status == 400 and "not found" in data["error"]
    status, _, data = dune.get("/api/screenings?movie=abc")
    assert status == 400 and data["error"]


def test_seats_map(dune):
    status, _, data = dune.get("/api/seats?screening=1")
    assert status == 200
    assert len(data["rows"]) == 5
    assert all(len(r["seats"]) == 8 for r in data["rows"])
    assert all(s["booked"] is False for r in data["rows"] for s in r["seats"])
    assert data["capacity"] == 40 and data["free"] == 40
    assert data["rows"][0]["label"] == "A" and data["rows"][0]["seats"][0]["seat"] == "A1"


# ---------------------------------------------------------------- W8 - W12 booking flow

def test_book_via_api(dune):
    status, _, data = dune.post("/api/book", ANA)
    assert status == 200
    assert data["id"] == 1 and data["screening_id"] == 1
    assert data["customer_name"] == "Ana Petrova"
    assert [(s["seat"], s["type"], s["price_cents"]) for s in data["seats"]] == [
        ("A1", "adult", 1000), ("A2", "child", 600), ("A3", "student", 800)]
    assert data["total_cents"] == 2400
    for seat in ("A1", "A2", "A3"):
        assert booked(dune, seat) is True
    assert booked(dune, "A4") is False


def test_double_booking_rejected(dune):
    assert dune.post("/api/book", ANA)[0] == 200
    status, _, data = dune.post("/api/book", {
        "screening_id": 1, "customer_name": "Bob", "seats": [{"seat": "A3"}, {"seat": "A4"}]})
    assert status == 400 and "A3 is already booked" in data["error"]
    assert booked(dune, "A4") is False
    # exact same booking again is rejected too
    status, _, data = dune.post("/api/book", ANA)
    assert status == 400 and "already booked" in data["error"]
    assert len(dune.get("/api/bookings?screening=1")[2]["bookings"]) == 1


@pytest.mark.parametrize("body, msg", [
    ({"seats": [{"seat": "B1"}, {"seat": "B1"}]}, "listed twice"),
    ({"seats": [{"seat": "B1"}, {"seat": "b1", "type": "child"}]}, "listed twice"),
    ({"seats": [{"seat": "F1"}]}, "does not exist"),
    ({"seats": [{"seat": "A9"}]}, "does not exist"),
    ({"seats": [{"seat": "B1", "type": "senior"}]}, "ticket type"),
    ({"customer_name": "  ", "seats": [{"seat": "B1"}]}, "name"),
    ({"seats": []}, ""),
    ({"seats": None}, ""),
    ({"seats": "B1"}, ""),
    ({"seats": [{"seat": "1A"}]}, ""),
    ({"seats": [{}]}, ""),
    ({"seats": ["B1:senior"]}, "ticket type"),  # core also accepts spec strings
    ({"seats": [5]}, ""),
    ({"screening_id": 99, "seats": [{"seat": "B1"}]}, "not found"),
    ({"screening_id": "1", "seats": [{"seat": "B1"}]}, ""),
    ({"customer_name": None, "seats": [{"seat": "B1"}]}, ""),
])
def test_book_bad_input(dune, body, msg):
    full = {"screening_id": 1, "customer_name": "Bob", **body}
    status, _, data = dune.post("/api/book", full)
    assert status == 400, data
    assert data["error"] and msg in data["error"]
    assert dune.get("/api/seats?screening=1")[2]["free"] == 40


def test_bookings_list(dune):
    assert dune.get("/api/bookings?screening=1")[2] == {"bookings": []}
    dune.post("/api/book", ANA)
    status, _, data = dune.get("/api/bookings?screening=1")
    assert status == 200
    [b] = data["bookings"]
    assert b["id"] == 1 and b["total_cents"] == 2400
    assert [s["seat"] for s in b["seats"]] == ["A1", "A2", "A3"]
    status, _, data = dune.get("/api/bookings?screening=99")
    assert status == 400 and "not found" in data["error"]


def test_report(dune):
    dune.post("/api/book", ANA)
    status, _, r = dune.get("/api/report?screening=1")
    assert status == 200
    assert (r["capacity"], r["sold"], r["free"], r["revenue_cents"], r["bookings"]) == (40, 3, 37, 2400, 1)
    assert r["sold_by_type"] == {"adult": 1, "child": 1, "student": 1}
    assert r["screening"]["id"] == 1


def test_cancel(dune):
    dune.post("/api/book", ANA)
    status, _, data = dune.post("/api/cancel", {"booking_id": 1})
    assert status == 200
    assert data == {"id": 1, "screening_id": 1, "seats_freed": 3, "refund_cents": 2400}
    status, _, data = dune.post("/api/cancel", {"booking_id": 1})
    assert status == 400 and "not found" in data["error"]
    r = dune.get("/api/report?screening=1")[2]
    assert r["sold"] == 0 and r["revenue_cents"] == 0
    assert booked(dune, "A1") is False
    # seat can be booked again
    assert dune.post("/api/book", {"screening_id": 1, "customer_name": "Bob", "seats": [{"seat": "A1"}]})[0] == 200


@pytest.mark.parametrize("body", [{}, {"booking_id": None}, {"booking_id": "1"}, {"booking_id": 99}])
def test_cancel_bad_input(dune, body):
    status, _, data = dune.post("/api/cancel", body)
    assert status == 400 and data["error"]


# ---------------------------------------------------------------- W13 bad GETs / 404

@pytest.mark.parametrize("path", [
    "/api/report?screening=abc", "/api/report", "/api/seats", "/api/seats?screening=",
    "/api/seats?screening=1.5", "/api/bookings", "/api/seats?screening=99",
    "/api/report?screening=99",
])
def test_bad_get_queries(dune, path):
    status, _, data = dune.get(path)
    assert status == 400, path
    assert isinstance(data["error"], str) and data["error"]


def test_unknown_paths(client):
    for path in ("/api/nope", "/nope", "/../pyproject.toml", "/static/app.js"):
        status, _, data = client.get(path)
        assert status == 404, path
        assert data["error"]
    status, _, data = client.post("/api/nope", {})
    assert status == 404 and data["error"]


def test_get_on_post_route_is_404(client):
    status, _, data = client.get("/api/movie/add")
    assert status == 404


# ---------------------------------------------------------------- W14 security

def test_post_without_token_forbidden(client):
    status, _, data = client.post("/api/movie/add", {"title": "Dune"}, token=False)
    assert status == 403 and data["error"]
    status, _, data = client.post("/api/movie/add", {"title": "Dune"}, token="wrong-token")
    assert status == 403 and data["error"]
    status, _, data = client.post("/api/movie/add", {"title": "Dune"}, token="")
    assert status == 403
    assert client.get("/api/movies")[2] == {"movies": []}


def test_post_wrong_token_changes_nothing(dune):
    dune.post("/api/book", ANA)
    assert dune.post("/api/cancel", {"booking_id": 1}, token="nope")[0] == 403
    assert dune.post("/api/book", {"screening_id": 1, "customer_name": "X", "seats": [{"seat": "E8"}]},
                     token=False)[0] == 403
    r = dune.get("/api/report?screening=1")[2]
    assert r["sold"] == 3 and r["bookings"] == 1


@pytest.mark.parametrize("origin", [
    "http://evil.com", "https://evil.com", "http://127.0.0.1.evil.com", "null", "http://localhost.evil.com:80",
])
def test_foreign_origin_forbidden(client, origin):
    status, _, data = client.post("/api/movie/add", {"title": "Dune"}, headers={"Origin": origin})
    assert status == 403 and data["error"]
    assert client.get("/api/movies")[2] == {"movies": []}


def test_local_origin_allowed(client):
    status, _, _ = client.post("/api/movie/add", {"title": "Dune"},
                               headers={"Origin": f"http://127.0.0.1:{client.port}"})
    assert status == 200
    status, _, _ = client.post("/api/movie/add", {"title": "Alien"},
                               headers={"Origin": f"http://localhost:{client.port}"})
    assert status == 200


def test_rejected_posts_always_get_403(client):
    """Every refused POST must actually deliver its 403 to the client.

    If the server answers before reading the request body and then closes the
    socket, Windows may reset the connection and the client never sees the 403.
    """
    body = json.dumps({"title": "Dune"}).encode()
    results = {}
    for i in range(300):
        hdrs = {"Content-Type": "application/json"}
        if i % 2:
            hdrs["Origin"] = "http://evil.com"
            hdrs["X-Token"] = client.token
        req = urllib.request.Request(client.base + "/api/movie/add", data=body, headers=hdrs, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                outcome = resp.status
        except urllib.error.HTTPError as exc:
            outcome = exc.code
            exc.close()
        except OSError as exc:
            outcome = type(exc).__name__
        results[outcome] = results.get(outcome, 0) + 1
    assert results == {403: 300}
    assert client.get("/api/movies")[2] == {"movies": []}


def test_foreign_host_forbidden(client):
    for method, path in (("GET", "/"), ("GET", "/api/movies"), ("POST", "/api/movie/add")):
        status, _, data = client.request(method, path, {"title": "Dune"} if method == "POST" else None,
                                         headers={"Host": "evil.com"})
        assert status == 403, (method, path)
        assert data["error"]
    status, _, _ = client.get("/", headers={"Host": f"localhost:{client.port}"})
    assert status == 200
    assert client.get("/api/movies")[2] == {"movies": []}


def test_foreign_host_does_not_leak_token(client):
    status, _, data = client.get("/", headers={"Host": "evil.com"})
    assert status == 403
    assert client.token not in json.dumps(data)


# ---------------------------------------------------------------- W15 body limits / JSON

def test_oversized_body_413(client):
    big = json.dumps({"title": "x" * (21 * 1024)}).encode()
    status, _, data = client.post("/api/movie/add", raw=big)
    assert status == 413 and data["error"]
    assert client.get("/api/movies")[2] == {"movies": []}


def test_body_just_under_limit_is_parsed(client):
    raw = json.dumps({"title": "Dune", "pad": "x" * (19 * 1024)}).encode()
    assert len(raw) <= 20 * 1024
    status, _, data = client.post("/api/movie/add", raw=raw)
    assert status == 200 and data["title"] == "Dune"


@pytest.mark.parametrize("raw", [b"{not json", b"[1, 2]", b'"Dune"', b"42", b"\xff\xfe", b"null"])
def test_bad_json_400(client, raw):
    status, _, data = client.post("/api/movie/add", raw=raw)
    assert status == 400, raw
    assert data["error"]


def test_empty_body_400(client):
    status, _, data = client.post("/api/movie/add")
    assert status == 400 and data["error"]


# ---------------------------------------------------------------- W16 shared db with CLI

def test_api_and_cli_share_db(dune, db, capsys):
    assert cli.main(["--db", str(db), "movie", "list"]) == 0
    assert capsys.readouterr().out == "1  Dune\n"
    assert cli.main(["--db", str(db), "book", "1", "--name", "Cli", "E8"]) == 0
    capsys.readouterr()
    assert booked(dune, "E8") is True
    assert dune.get("/api/bookings?screening=1")[2]["bookings"][0]["customer_name"] == "Cli"


def test_core_data_visible_in_api(client, db):
    core.add_movie(db, "Alien")
    assert client.get("/api/movies")[2] == {"movies": [{"id": 1, "title": "Alien"}]}


def test_concurrent_bookings_one_wins(dune):
    """Many threads try to book the same seat; exactly one succeeds."""
    results = []

    def go(i):
        results.append(dune.post("/api/book", {
            "screening_id": 1, "customer_name": f"C{i}", "seats": [{"seat": "C5"}]})[0])

    threads = [threading.Thread(target=go, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert sorted(results) == [200] + [400] * 9
    assert dune.get("/api/report?screening=1")[2]["sold"] == 1


# ---------------------------------------------------------------- W17 CLI `web`

def test_web_help_exits_0(capsys):
    # cli.main catches argparse's SystemExit and returns the code
    assert cli.main(["web", "--help"]) == 0
    out = capsys.readouterr().out
    assert "--port" in out and "--no-browser" in out


def test_web_command_calls_run(monkeypatch, db, capsys):
    calls = []
    monkeypatch.setattr(web, "run", lambda d, p, open_browser=True: calls.append((d, p, open_browser)) or 0)
    assert cli.main(["--db", str(db), "web", "--port", "9999", "--no-browser"]) == 0
    assert len(calls) == 1
    d, p, ob = calls[0]
    assert Path(d) == db and p == 9999 and ob is False
    calls.clear()
    assert cli.main(["--db", str(db), "web"]) == 0
    assert calls[0][1] == 8772 and calls[0][2] is True


def test_web_bad_port_exits_2(capsys):
    assert cli.main(["web", "--port", "abc"]) == 2


def test_web_port_in_use_is_refused(db):
    """A second server on a busy port must fail with OSError (not silently share the port).

    Calls make_server directly instead of `cli.main([... "web" ...])` so a defect
    cannot leave a blocking serve_forever running inside the test run.
    """
    blocker = web.make_server(db, 0)
    second = None
    try:
        port = blocker.server_address[1]
        with pytest.raises(OSError):
            second = web.make_server(db, port)
    finally:
        if second is not None:
            second.server_close()
        blocker.server_close()


def test_web_port_in_use_cli_message(db, capsys, monkeypatch):
    """When the port cannot be used, `web` prints `Error:` and exits 1."""
    def boom(*a, **k):
        raise OSError("cannot start server on 127.0.0.1:1: address in use")
    monkeypatch.setattr(web, "make_server", boom)
    code = cli.main(["--db", str(db), "web", "--port", "1", "--no-browser"])
    out, err = capsys.readouterr()
    assert code == 1
    assert err.startswith("Error:") and "Traceback" not in err


def test_web_subprocess_end_to_end(tmp_path):
    """`python -m cinemabook web --no-browser --port N` serves the page; then it is killed."""
    port = free_port()
    dbf = tmp_path / "sub.db"
    import os
    env = {**os.environ, "PYTHONPATH": SRC}
    env.pop("CINEMABOOK_DB", None)
    proc = subprocess.Popen(
        [sys.executable, "-m", "cinemabook", "--db", str(dbf), "web", "--no-browser", "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    try:
        html = None
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as resp:
                    html = resp.read().decode()
                break
            except (urllib.error.URLError, ConnectionError):
                if proc.poll() is not None:
                    break
                time.sleep(0.2)
        assert html is not None, proc.stderr.read().decode() if proc.poll() is not None else "no response"
        token = re.search(r'name="api-token"\s+content="([^"]+)"', html).group(1)
        assert token != "__TOKEN__"
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/movie/add", data=json.dumps({"title": "Dune"}).encode(),
            headers={"X-Token": token, "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert json.loads(resp.read()) == {"id": 1, "title": "Dune"}
    finally:
        proc.kill()
        proc.wait(timeout=10)
        proc.stdout.close()
        proc.stderr.close()
    assert core.list_movies(dbf) == [{"id": 1, "title": "Dune"}]
