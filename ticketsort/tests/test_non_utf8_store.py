"""Tests for a store file that is not valid UTF-8 (bytes b"\\xff\\xfe\\x00bad").

- CLI `movie list` must exit 1 with a one-line message on stderr and no traceback.
- Web GET /api/movies must answer 400 with a JSON {"error": "..."} body.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ticketsort import cli, web

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
BAD_BYTES = b"\xff\xfe\x00bad"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("TICKETSORT_DATA", raising=False)


@pytest.fixture
def bad_store(tmp_path) -> Path:
    path = tmp_path / "bad-encoding.json"
    path.write_bytes(BAD_BYTES)
    return path


# ---------------------------------------------------------------- CLI

def test_cli_movie_list_non_utf8_store_exits_1_with_clean_message(bad_store, capsys):
    code = cli.main(["--data", str(bad_store), "movie", "list"])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "error:" in captured.err
    assert "corrupt" in captured.err.lower() or "utf-8" in captured.err.lower()
    assert "Traceback" not in captured.err
    assert "Traceback" not in captured.out


def test_cli_movie_list_non_utf8_store_subprocess_no_traceback(bad_store, tmp_path):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    env.pop("TICKETSORT_DATA", None)
    result = subprocess.run(
        [sys.executable, "-m", "ticketsort", "--data", str(bad_store), "movie", "list"],
        capture_output=True,
        timeout=60,
        cwd=str(tmp_path),
        env=env,
    )
    stdout = result.stdout.decode("utf-8", errors="replace")
    stderr = result.stderr.decode("utf-8", errors="replace")
    assert result.returncode == 1, stderr
    assert "Traceback" not in stderr
    assert "Traceback" not in stdout
    assert stdout == ""
    assert stderr.strip().startswith("error:")
    assert len(stderr.strip().splitlines()) == 1
    # the bad file must not be modified by a read command
    assert bad_store.read_bytes() == BAD_BYTES


# ---------------------------------------------------------------- web

@pytest.fixture
def server(bad_store):
    srv = web.make_server(bad_store, port=0)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)


def test_web_get_movies_non_utf8_store_returns_400_json_error(server):
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/api/movies"
    req = urllib.request.Request(url, headers={"Host": f"127.0.0.1:{port}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status, body, ctype = resp.status, resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        status, body, ctype = exc.code, exc.read(), exc.headers.get("Content-Type", "")
    assert status == 400
    assert ctype.startswith("application/json")
    payload = json.loads(body.decode("utf-8"))
    assert isinstance(payload.get("error"), str)
    assert payload["error"].strip() != ""
    assert "Traceback" not in payload["error"]
    assert "corrupt" in payload["error"].lower() or "utf-8" in payload["error"].lower()
