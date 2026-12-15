"""Web page / JSON API tests (W1-W12 in docs/PLAN.md)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

import pytest

from conftest import read_json
from recipebox import cli, web

PANCAKES = {"name": "Pancakes", "servings": 2,
            "ingredients": ["200 g flour", "2 eggs", "300 ml milk"]}
OMELETTE = {"name": "Omelette", "servings": 1,
            "ingredients": ["3 eggs", "50 ml milk", "1 tbsp butter"]}


class Client:
    def __init__(self, port: int, token: str) -> None:
        self.base = f"http://127.0.0.1:{port}"
        self.token = token

    def request(self, method: str, path: str, body=None, headers=None, raw: bytes | None = None):
        data = raw
        if data is None and body is not None:
            data = json.dumps(body).encode("utf-8")
        hdrs = {"Content-Type": "application/json"}
        if method == "POST":
            hdrs["X-Token"] = self.token
        hdrs.update(headers or {})
        hdrs = {k: v for k, v in hdrs.items() if v is not None}
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            ctype = exc.headers.get("Content-Type", "")
            exc.close()
            return exc.code, ctype, payload

    def get(self, path: str, **kw):
        status, _, payload = self.request("GET", path, **kw)
        return status, json.loads(payload.decode("utf-8"))

    def post(self, path: str, body=None, **kw):
        status, _, payload = self.request("POST", path, body=body, **kw)
        return status, json.loads(payload.decode("utf-8"))


@pytest.fixture
def server(tmp_path: Path):
    path = tmp_path / "data" / "recipes.json"
    srv, app = web.make_server(path, port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv, app, path, Client(srv.server_address[1], app.token)
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)


@pytest.fixture
def client(server):
    return server[3]


@pytest.fixture
def path(server):
    return server[2]


@pytest.fixture
def both(client):
    assert client.post("/api/add", PANCAKES)[0] == 200
    assert client.post("/api/add", OMELETTE)[0] == 200
    return client


# ---------------------------------------------------------------- W1 static

def test_w1_index_has_real_token(server):
    _, app, _, c = server
    status, ctype, payload = c.request("GET", "/")
    html = payload.decode("utf-8")
    assert status == 200
    assert "text/html" in ctype
    assert f'<meta name="token" content="{app.token}">' in html
    assert "{{TOKEN}}" not in html


@pytest.mark.parametrize("asset,ctype", [("/app.css", "text/css"), ("/app.js", "javascript")])
def test_w1_static_assets(client, asset, ctype):
    status, got_type, payload = client.request("GET", asset)
    assert status == 200
    assert ctype in got_type
    assert len(payload) > 0


@pytest.mark.parametrize("p", ["/nope", "/api/unknown", "/../pyproject.toml", "/static/app.js"])
def test_w1_unknown_path_404_json(client, p):
    status, body = client.get(p)
    assert status == 404
    assert "error" in body


def test_w1_unknown_post_path_404(client):
    status, body = client.post("/api/nothing", {})
    assert status == 404 and "error" in body


# ---------------------------------------------------------------- W2 add

def test_w2_add_pancakes(client, path, capsys):
    status, body = client.post("/api/add", PANCAKES)
    assert status == 200
    r = body["recipe"]
    assert r["name"] == "Pancakes" and r["servings"] == 2
    assert r["ingredients"] == [
        {"name": "flour", "quantity": 200, "unit": "g"},
        {"name": "eggs", "quantity": 2, "unit": ""},
        {"name": "milk", "quantity": 300, "unit": "ml"},
    ]
    assert r["lines"] == ["200 g flour", "2 eggs", "300 ml milk"]
    assert r["notes"] == ""
    data = read_json(path)
    assert data["recipes"][0]["name"] == "Pancakes"
    code = cli.main(["--file", str(path), "list"])
    out = capsys.readouterr().out
    assert code == 0
    assert out == "Pancakes (2 servings, 3 ingredients)\n"


def test_w2_servings_as_string_and_notes(client, path):
    status, body = client.post("/api/add", {**PANCAKES, "servings": "2", "notes": "Hot pan"})
    assert status == 200
    assert body["recipe"]["servings"] == 2
    assert body["recipe"]["notes"] == "Hot pan"
    assert read_json(path)["recipes"][0]["notes"] == "Hot pan"


def test_w2_unicode_name_roundtrip(client):
    status, body = client.post("/api/add", {"name": "Ćevapi šarena", "servings": 1,
                                            "ingredients": ["1 kg mleveno"]})
    assert status == 200
    status, body = client.get("/api/recipe?" + urlencode({"name": "ćevapi šarena"}))
    assert status == 200 and body["recipe"]["name"] == "Ćevapi šarena"


# ---------------------------------------------------------------- W3 duplicate

def test_w3_duplicate(client, path):
    client.post("/api/add", PANCAKES)
    before = path.read_bytes()
    status, body = client.post("/api/add", {**PANCAKES, "name": "pancakes"})
    assert status == 400
    assert body == {"error": "recipe 'pancakes' already exists"}
    assert path.read_bytes() == before


# ---------------------------------------------------------------- W4 validation

@pytest.mark.parametrize("servings", [0, -1, "x", True, False, None, 1.5, "", [2]])
def test_w4_bad_servings(client, path, servings):
    status, body = client.post("/api/add", {**PANCAKES, "servings": servings})
    assert status == 400
    assert isinstance(body.get("error"), str) and body["error"]
    assert not path.exists()


def test_w4_missing_servings(client, path):
    body = {k: v for k, v in PANCAKES.items() if k != "servings"}
    status, resp = client.post("/api/add", body)
    assert status == 400 and "error" in resp
    assert not path.exists()


@pytest.mark.parametrize("ingredients", [[], ["", "   "]])
def test_w4_no_ingredients(client, path, ingredients):
    status, body = client.post("/api/add", {**PANCAKES, "ingredients": ingredients})
    assert status == 400
    assert body == {"error": "at least one ingredient is required"}
    assert not path.exists()


@pytest.mark.parametrize("ingredients", [None, "200 g flour", [1, 2], [None]])
def test_w4_ingredients_wrong_type(client, path, ingredients):
    status, body = client.post("/api/add", {**PANCAKES, "ingredients": ingredients})
    assert status == 400 and "error" in body
    assert not path.exists()


def test_w4_invalid_quantity_message(client, path):
    status, body = client.post("/api/add", {**PANCAKES, "ingredients": ["abc flour"]})
    assert status == 400
    assert body == {"error": "invalid quantity 'abc' in 'abc flour'"}
    assert not path.exists()


def test_w4_missing_ingredient_name(client, path):
    status, body = client.post("/api/add", {**PANCAKES, "ingredients": ["200 g"]})
    assert status == 400 and body["error"]
    assert not path.exists()


@pytest.mark.parametrize("name", [None, "", "   ", 5])
def test_w4_bad_name(client, path, name):
    body = dict(PANCAKES)
    if name is None:
        del body["name"]
    else:
        body["name"] = name
    status, resp = client.post("/api/add", body)
    assert status == 400 and resp["error"]
    assert not path.exists()


def test_w4_huge_servings_ok(client):
    status, body = client.post("/api/add", {**PANCAKES, "servings": 1000000})
    assert status == 200 and body["recipe"]["servings"] == 1000000


# ---------------------------------------------------------------- W5 list

def test_w5_empty_list_does_not_create_file(client, path):
    status, body = client.get("/api/recipes")
    assert status == 200
    assert body == {"recipes": []}
    assert not path.exists()
    assert not path.parent.exists()


def test_w5_sorted(both):
    status, body = both.get("/api/recipes")
    assert status == 200
    assert [r["name"] for r in body["recipes"]] == ["Omelette", "Pancakes"]
    r = body["recipes"][1]
    assert set(r) >= {"name", "servings", "ingredients", "notes", "lines"}
    assert r["lines"] == ["200 g flour", "2 eggs", "300 ml milk"]


def test_w5_sees_cli_changes(client, path, capsys):
    assert cli.main(["--file", str(path), "add", "zebra cake", "--servings", "1",
                     "--ingredient", "1 egg"]) == 0
    assert cli.main(["--file", str(path), "add", "Apple pie", "--servings", "1",
                     "--ingredient", "1 apple"]) == 0
    capsys.readouterr()
    _, body = client.get("/api/recipes")
    assert [r["name"] for r in body["recipes"]] == ["Apple pie", "zebra cake"]


# ---------------------------------------------------------------- W6 recipe

def test_w6_get_recipe_case_insensitive(both):
    status, body = both.get("/api/recipe?name=PANCAKES")
    assert status == 200
    assert body["recipe"]["name"] == "Pancakes"
    assert body["recipe"]["lines"] == ["200 g flour", "2 eggs", "300 ml milk"]


def test_w6_unknown(both):
    status, body = both.get("/api/recipe?name=Unknown")
    assert status == 400
    assert body == {"error": "recipe 'Unknown' not found"}


def test_w6_missing_name(both):
    status, body = both.get("/api/recipe")
    assert status == 400 and body["error"]


# ---------------------------------------------------------------- W7 scale

def test_w7_scale(both, path):
    before = path.read_bytes()
    status, body = both.get("/api/scale?name=pancakes&people=3")
    assert status == 200
    assert body["from_servings"] == 2
    assert body["to_servings"] == 3
    assert body["name"] == "Pancakes"
    assert body["recipe"]["lines"] == ["300 g flour", "3 eggs", "450 ml milk"]
    assert path.read_bytes() == before
    _, stored = both.get("/api/recipe?name=pancakes")
    assert stored["recipe"]["servings"] == 2
    assert stored["recipe"]["lines"] == ["200 g flour", "2 eggs", "300 ml milk"]


@pytest.mark.parametrize("people", ["0", "x", "-1", "1.5", ""])
def test_w7_bad_people(both, people):
    status, body = both.get("/api/scale?" + urlencode({"name": "pancakes", "people": people}))
    assert status == 400 and body["error"]


def test_w7_unknown(both):
    status, body = both.get("/api/scale?name=Unknown&people=2")
    assert status == 400
    assert body == {"error": "recipe 'Unknown' not found"}


# ---------------------------------------------------------------- W8 shop

def test_w8_shop(both):
    status, body = both.get("/api/shop?spec=Pancakes&spec=Omelette")
    assert status == 200
    assert body["recipe_count"] == 2
    assert body["lines"] == ["15 ml butter", "5 eggs", "200 g flour", "350 ml milk"]
    assert body["items"][0] == {"name": "butter", "quantity": 15, "unit": "ml"}


def test_w8_shop_scaled(both):
    status, body = both.get("/api/shop?spec=Pancakes:4&spec=Omelette")
    assert status == 200
    assert body["lines"] == ["15 ml butter", "7 eggs", "400 g flour", "650 ml milk"]


def test_w8_same_recipe_twice(both):
    status, body = both.get("/api/shop?spec=Omelette&spec=omelette")
    assert status == 200
    assert body["recipe_count"] == 2
    assert "6 eggs" in body["lines"]


@pytest.mark.parametrize("query", ["spec=Pancakes:0", "spec=Pancakes:x",
                                   "spec=Pancakes&spec=Unknown", "", "spec="])
def test_w8_bad_specs(both, query):
    status, body = both.get("/api/shop?" + query)
    assert status == 400 and body["error"]


def test_w8_unknown_message(both):
    status, body = both.get("/api/shop?spec=Unknown")
    assert body == {"error": "recipe 'Unknown' not found"}


# ---------------------------------------------------------------- W9 delete

def test_w9_delete(both, path):
    status, body = both.post("/api/delete", {"name": "pancakes"})
    assert status == 200
    assert body == {"deleted": "Pancakes"}
    names = [r["name"] for r in read_json(path)["recipes"]]
    assert names == ["Omelette"]
    status, body = both.post("/api/delete", {"name": "pancakes"})
    assert status == 400
    assert body == {"error": "recipe 'pancakes' not found"}


@pytest.mark.parametrize("payload", [{}, {"name": ""}, {"name": 3}])
def test_w9_delete_bad_name(both, path, payload):
    before = path.read_bytes()
    status, body = both.post("/api/delete", payload)
    assert status == 400 and body["error"]
    assert path.read_bytes() == before


# ---------------------------------------------------------------- W10 invalid JSON file

def _break_file(path: Path) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    return path.read_bytes()


@pytest.mark.parametrize("method,route,body", [
    ("GET", "/api/recipes", None),
    ("GET", "/api/recipe?name=Pancakes", None),
    ("GET", "/api/scale?name=Pancakes&people=2", None),
    ("GET", "/api/shop?spec=Pancakes", None),
    ("POST", "/api/add", PANCAKES),
    ("POST", "/api/delete", {"name": "Pancakes"}),
])
def test_w10_invalid_json_file(client, path, method, route, body):
    before = _break_file(path)
    if method == "GET":
        status, resp = client.get(route)
    else:
        status, resp = client.post(route, body)
    assert status == 400
    assert resp["error"].startswith("could not read ")
    assert resp["error"].endswith(": invalid JSON")
    assert str(path) in resp["error"] or path.name in resp["error"]
    assert path.read_bytes() == before


# ---------------------------------------------------------------- W11 security

@pytest.mark.parametrize("token", [None, "", "wrong-token"])
def test_w11_bad_token(client, path, token):
    for route, body in (("/api/add", PANCAKES), ("/api/delete", {"name": "x"})):
        status, resp = client.post(route, body, headers={"X-Token": token})
        assert status == 403
        assert resp["error"]
    assert not path.exists()


def test_w11_bad_token_does_not_delete(both, path):
    before = path.read_bytes()
    status, _ = both.post("/api/delete", {"name": "Pancakes"}, headers={"X-Token": "nope"})
    assert status == 403
    assert path.read_bytes() == before


@pytest.mark.parametrize("origin", ["http://evil.com", "https://127.0.0.1", "null",
                                    "http://127.0.0.1.evil.com"])
def test_w11_foreign_origin(client, path, origin):
    status, resp = client.post("/api/add", PANCAKES, headers={"Origin": origin})
    assert status == 403 and resp["error"]
    assert not path.exists()


def test_w11_same_origin_allowed(server):
    srv, _, path, c = server
    origin = f"http://127.0.0.1:{srv.server_address[1]}"
    status, _ = c.post("/api/add", PANCAKES, headers={"Origin": origin})
    assert status == 200


@pytest.mark.parametrize("method,route", [("GET", "/"), ("GET", "/api/recipes"),
                                          ("POST", "/api/add")])
def test_w11_foreign_host(client, path, method, route):
    body = PANCAKES if method == "POST" else None
    status, _, payload = client.request(method, route, body=body, headers={"Host": "evil.com"})
    assert status == 403
    assert "error" in json.loads(payload.decode("utf-8"))
    assert not path.exists()


def test_w11_body_too_large(client, path):
    big = {**PANCAKES, "notes": "x" * (21 * 1024)}
    status, _, payload = client.request("POST", "/api/add", body=big)
    assert status == 413
    assert "error" in json.loads(payload.decode("utf-8"))
    assert not path.exists()


def test_w11_body_just_under_limit_ok(client):
    body = {**PANCAKES, "notes": "x" * (19 * 1024)}
    status, _ = client.post("/api/add", body)
    assert status == 200


@pytest.mark.parametrize("raw", [b"{not json", b"[1, 2]", b"\"text\"", b"42", b"\xff\xfe"])
def test_w11_body_not_json_object(client, path, raw):
    status, _, payload = client.request("POST", "/api/add", raw=raw)
    assert status == 400
    assert json.loads(payload.decode("utf-8"))["error"]
    assert not path.exists()


def test_w11_listens_on_localhost_only(server):
    srv = server[0]
    assert srv.server_address[0] == "127.0.0.1"


def test_w11_token_is_random_per_start(tmp_path):
    s1, a1 = web.make_server(tmp_path / "a.json", port=0)
    s2, a2 = web.make_server(tmp_path / "a.json", port=0)
    try:
        assert a1.token != a2.token
        assert len(a1.token) >= 16
    finally:
        s1.server_close()
        s2.server_close()


def test_errors_never_leak_traceback(client):
    # wrong types in many fields together still give a clean JSON error
    status, body = client.post("/api/add", {"name": ["x"], "servings": {}, "ingredients": 5,
                                            "notes": 7})
    assert status == 400
    assert "Traceback" not in body["error"]


# ---------------------------------------------------------------- W12 CLI

@pytest.mark.parametrize("port", ["99999", "-1"])
def test_w12_bad_port(db, run, port):
    code, out, err = run("web", "--port", port, "--no-browser")
    assert code == 1
    assert err.startswith("Error: ")
    assert "port" in err


def test_w12_non_integer_port_is_usage_error(db, run):
    with pytest.raises(SystemExit) as exc:
        run("web", "--port", "abc")
    assert exc.value.code == 2


def test_w12_web_uses_same_file_rules(db, run, monkeypatch, tmp_path):
    calls = []

    def fake_run(path, port=web.DEFAULT_PORT, open_browser=True):
        calls.append((Path(path), port, open_browser))
        return 0

    monkeypatch.setattr(web, "run", fake_run)
    assert run("web", "--no-browser")[0] == 0
    other = tmp_path / "other.json"
    assert run("--file", str(other), "web", "--port", "9000")[0] == 0
    assert calls[0] == (db, 8770, False)
    assert calls[1] == (other, 9000, True)


def test_w12_server_start_failure_is_user_error(db, run, monkeypatch):
    def failing_run(path, port=web.DEFAULT_PORT, open_browser=True):
        raise OSError("address already in use")

    monkeypatch.setattr(web, "run", failing_run)
    code, out, err = run("web", "--port", "8770", "--no-browser")
    assert code == 1
    assert err.startswith("Error: could not start the web server on port 8770")


def test_w12_other_commands_unchanged(pancakes, run):
    code, out, _ = run("show", "pancakes")
    assert code == 0
    assert out == "Pancakes (2 servings)\n- 200 g flour\n- 2 eggs\n- 300 ml milk\n"
    code, out, _ = run("scale", "pancakes", "3")
    assert out == "Pancakes (scaled from 2 to 3 servings)\n- 300 g flour\n- 3 eggs\n- 450 ml milk\n"


# ------------------------------------------- review MUST FIX 1: busy port

def test_w12_second_make_server_same_port_raises(tmp_path):
    first, _ = web.make_server(tmp_path / "a.json", port=0)
    try:
        port = first.server_address[1]
        second = None
        try:
            with pytest.raises(OSError):
                second = web.make_server(tmp_path / "b.json", port=port)[0]
        finally:
            if second is not None:
                second.server_close()
    finally:
        first.server_close()


def test_w12_busy_port_still_raises_while_first_is_serving(tmp_path):
    first, _ = web.make_server(tmp_path / "a.json", port=0)
    thread = threading.Thread(target=first.serve_forever, daemon=True)
    thread.start()
    try:
        port = first.server_address[1]
        second = None
        try:
            with pytest.raises(OSError):
                second = web.make_server(tmp_path / "b.json", port=port)[0]
        finally:
            if second is not None:
                second.server_close()
    finally:
        first.shutdown()
        first.server_close()
        thread.join(timeout=5)


def test_w12_cli_busy_port_in_process(db, run, monkeypatch, tmp_path):
    # Guard against hangs: if binding wrongly succeeds, serve_forever returns at once.
    served = []
    monkeypatch.setattr(web._Server, "serve_forever",
                        lambda self, *a, **k: served.append(self.server_address))
    first, _ = web.make_server(tmp_path / "other.json", port=0)
    try:
        port = first.server_address[1]
        code, out, err = run("web", "--no-browser", "--port", str(port))
    finally:
        first.server_close()
    assert served == []
    assert code == 1
    assert err.startswith(f"Error: could not start the web server on port {port}")
    assert "Traceback" not in err


def test_w12_cli_busy_port_subprocess(tmp_path):
    import subprocess
    import sys

    first, _ = web.make_server(tmp_path / "other.json", port=0)
    thread = threading.Thread(target=first.serve_forever, daemon=True)
    thread.start()
    try:
        port = first.server_address[1]
        res = subprocess.run(
            [sys.executable, "-m", "recipebox", "--file", str(tmp_path / "r.json"),
             "web", "--no-browser", "--port", str(port)],
            capture_output=True, text=True, timeout=30,
        )
    finally:
        first.shutdown()
        first.server_close()
        thread.join(timeout=5)
    assert res.returncode == 1
    assert res.stderr.startswith(f"Error: could not start the web server on port {port}")
    assert "Traceback" not in res.stderr
    assert "RecipeBox web page" not in res.stdout


# ------------------------------------------- review MUST FIX 2: bad values -> 400

BAD_VALUE_DATA = {
    "servings_0": '{"version": 1, "recipes": [{"name": "Pancakes", "servings": 0, '
                  '"ingredients": [{"name": "flour", "quantity": 100, "unit": "g"}]}]}',
    "servings_-1": '{"version": 1, "recipes": [{"name": "Pancakes", "servings": -1, '
                   '"ingredients": [{"name": "flour", "quantity": 100, "unit": "g"}]}]}',
    "quantity_0": '{"version": 1, "recipes": [{"name": "Pancakes", "servings": 2, '
                  '"ingredients": [{"name": "flour", "quantity": 0, "unit": "g"}]}]}',
    "quantity_NaN": '{"version": 1, "recipes": [{"name": "Pancakes", "servings": 2, '
                    '"ingredients": [{"name": "flour", "quantity": NaN, "unit": "g"}]}]}',
}


@pytest.mark.parametrize("case", sorted(BAD_VALUE_DATA))
@pytest.mark.parametrize("method,route,body", [
    ("GET", "/api/recipes", None),
    ("GET", "/api/recipe?name=Pancakes", None),
    ("GET", "/api/scale?name=Pancakes&people=4", None),
    ("GET", "/api/shop?spec=Pancakes%3A4", None),
    ("POST", "/api/add", OMELETTE),
    ("POST", "/api/delete", {"name": "Pancakes"}),
])
def test_w10_invalid_values_in_file_give_400(client, path, case, method, route, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(BAD_VALUE_DATA[case], encoding="utf-8")
    before = path.read_bytes()
    if method == "GET":
        status, resp = client.get(route)
    else:
        status, resp = client.post(route, body)
    assert status == 400
    assert resp["error"].startswith("could not read ")
    assert "invalid format" in resp["error"]
    assert "Traceback" not in resp["error"]
    assert path.read_bytes() == before
