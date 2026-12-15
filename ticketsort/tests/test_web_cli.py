"""Tests for the `ticketsort web` command: argument handling only.

web.run is replaced with a fake in most tests, so no server is started and
nothing blocks. The one test that uses a real port occupies it first, so the
command fails at bind time and returns at once.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from ticketsort import cli, web
from ticketsort.storage import resolve_store_path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("TICKETSORT_DATA", raising=False)
    monkeypatch.chdir(tmp_path)  # default store file would land here, not in the project


@pytest.fixture
def fake_run(monkeypatch):
    """Replace web.run with a recorder. Returns the list of recorded calls."""
    calls: list[tuple[Path, int, bool]] = []

    def recorder(store_path, port=web.DEFAULT_PORT, open_browser=True):
        calls.append((store_path, port, open_browser))
        return 0

    monkeypatch.setattr(web, "run", recorder)
    return calls


def test_web_help_lists_port_and_no_browser(capsys):
    assert cli.main(["web", "--help"]) == 0
    out = capsys.readouterr().out
    assert "--port" in out
    assert "--no-browser" in out
    assert "--data" in out


def test_top_help_lists_web_command(capsys):
    assert cli.main(["--help"]) == 0
    assert "web" in capsys.readouterr().out


def test_web_defaults_to_default_port_and_opens_browser(fake_run):
    assert cli.main(["web"]) == 0
    assert len(fake_run) == 1
    store_path, port, open_browser = fake_run[0]
    assert port == web.DEFAULT_PORT == 8771
    assert open_browser is True
    assert store_path == Path("ticketsort-data.json")


def test_web_no_browser_flag(fake_run):
    assert cli.main(["web", "--no-browser"]) == 0
    assert fake_run[0][2] is False


@pytest.mark.parametrize("port", [1, 80, 8080, 65535])
def test_web_accepts_ports_in_range(fake_run, port):
    assert cli.main(["web", "--port", str(port), "--no-browser"]) == 0
    assert fake_run[-1][1] == port


@pytest.mark.parametrize("bad", ["abc", "", "80.5", "8o80", "0x1F90"])
def test_web_port_not_a_number_exits_2(fake_run, capsys, bad):
    assert cli.main(["web", "--port", bad, "--no-browser"]) == 2
    assert "port must be a number" in capsys.readouterr().err
    assert fake_run == []


@pytest.mark.parametrize("bad", ["0", "-1", "65536", "99999"])
def test_web_port_out_of_range_exits_2(fake_run, capsys, bad):
    assert cli.main(["web", "--port", bad, "--no-browser"]) == 2
    assert "port must be from 1 to 65535" in capsys.readouterr().err
    assert fake_run == []


def test_web_port_without_value_exits_2(fake_run, capsys):
    assert cli.main(["web", "--port"]) == 2
    assert "expected one argument" in capsys.readouterr().err
    assert fake_run == []


def test_web_unknown_option_exits_2(fake_run, capsys):
    assert cli.main(["web", "--open-all-doors"]) == 2
    assert fake_run == []


def test_web_extra_positional_argument_exits_2(fake_run, capsys):
    assert cli.main(["web", "extra"]) == 2
    assert fake_run == []


def test_web_data_flag_after_subcommand(fake_run, tmp_path):
    target = tmp_path / "other.json"
    assert cli.main(["web", "--data", str(target), "--no-browser"]) == 0
    assert fake_run[0][0] == target


def test_web_data_flag_before_subcommand(fake_run, tmp_path):
    target = tmp_path / "top.json"
    assert cli.main(["--data", str(target), "web", "--no-browser"]) == 0
    assert fake_run[0][0] == target


def test_web_uses_environment_variable_without_flag(fake_run, tmp_path, monkeypatch):
    target = tmp_path / "env.json"
    monkeypatch.setenv("TICKETSORT_DATA", str(target))
    assert cli.main(["web", "--no-browser"]) == 0
    assert fake_run[0][0] == target


def test_web_flag_wins_over_environment_variable(fake_run, tmp_path, monkeypatch):
    monkeypatch.setenv("TICKETSORT_DATA", str(tmp_path / "env.json"))
    flagged = tmp_path / "flag.json"
    assert cli.main(["web", "--data", str(flagged), "--no-browser"]) == 0
    assert fake_run[0][0] == flagged


def test_web_port_and_data_together(fake_run, tmp_path):
    target = tmp_path / "both.json"
    assert cli.main(["web", "--port", "9123", "--data", str(target)]) == 0
    store_path, port, open_browser = fake_run[0]
    assert (store_path, port, open_browser) == (target, 9123, True)


def test_web_run_failure_code_is_returned(monkeypatch):
    monkeypatch.setattr(web, "run", lambda *a, **k: 1)
    assert cli.main(["web", "--no-browser"]) == 1


def test_web_returns_int(fake_run):
    assert isinstance(cli.main(["web", "--no-browser"]), int)


def test_busy_port_gives_clean_error_and_exit_1(tmp_path, capsys):
    busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        code = cli.main(["web", "--port", str(port), "--no-browser", "--data", str(tmp_path / "d.json")])
    finally:
        busy.close()
    assert code == 1
    err = capsys.readouterr().err
    assert f"port {port}" in err
    assert "--port" in err
    assert "Traceback" not in err


def test_web_run_opens_browser_when_asked(monkeypatch, tmp_path, capsys):
    opened: list[str] = []
    monkeypatch.setattr(web.webbrowser, "open", lambda url: opened.append(url) or True)

    def stop_at_once(self, *args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(web._Server, "serve_forever", stop_at_once)
    assert web.run(tmp_path / "d.json", 0, open_browser=True) == 0
    assert len(opened) == 1 and opened[0].startswith("http://127.0.0.1:")
    assert "Stopped." in capsys.readouterr().out


def test_web_run_does_not_open_browser_with_no_browser(monkeypatch, tmp_path):
    opened: list[str] = []
    monkeypatch.setattr(web.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(web._Server, "serve_forever", lambda self, *a, **k: (_ for _ in ()).throw(KeyboardInterrupt))
    assert web.run(tmp_path / "d.json", 0, open_browser=False) == 0
    assert opened == []


def test_web_run_survives_browser_failure(monkeypatch, tmp_path):
    def broken(url):
        raise RuntimeError("no browser here")

    monkeypatch.setattr(web.webbrowser, "open", broken)
    monkeypatch.setattr(web._Server, "serve_forever", lambda self, *a, **k: (_ for _ in ()).throw(KeyboardInterrupt))
    assert web.run(tmp_path / "d.json", 0, open_browser=True) == 0


def test_resolve_store_path_for_web_matches_precedence(monkeypatch):
    monkeypatch.setenv("TICKETSORT_DATA", "env.json")
    assert resolve_store_path("flag.json") == Path("flag.json")
    assert resolve_store_path(None) == Path("env.json")


# ---------------------------------------------------------------- subprocess checks

def _run_module(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.pop("TICKETSORT_DATA", None)
    env["PYTHONPATH"] = str(SRC_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "ticketsort", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def test_subprocess_web_help_exit_0(tmp_path):
    proc = _run_module(tmp_path, "web", "--help")
    assert proc.returncode == 0
    assert "--port" in proc.stdout


@pytest.mark.parametrize("args", [["web", "--port", "abc"], ["web", "--port", "0"]])
def test_subprocess_bad_port_exit_2_no_traceback(tmp_path, args):
    proc = _run_module(tmp_path, *args)
    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr
    assert "port" in proc.stderr
