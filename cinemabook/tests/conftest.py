"""Shared fixtures for cinemabook tests."""

from __future__ import annotations

import pytest

from cinemabook import cli, core


@pytest.fixture(autouse=True)
def _no_env_db(monkeypatch):
    """Make sure a CINEMABOOK_DB from the shell never leaks into tests."""
    monkeypatch.delenv("CINEMABOOK_DB", raising=False)


@pytest.fixture
def db(tmp_path):
    """Path to a fresh (not yet created) SQLite database file."""
    return tmp_path / "test.db"


@pytest.fixture
def dune_db(db):
    """Database with movie 1 'Dune' and screening 1 (2026-12-20 19:30, 5x8, default prices)."""
    core.add_movie(db, "Dune")
    core.add_screening(db, 1, "2026-12-20", "19:30", 5, 8)
    return db


@pytest.fixture
def run(db, capsys):
    """Run the CLI against the test db. Returns (exit_code, stdout, stderr)."""

    def _run(*args: str):
        code = cli.main(["--db", str(db), *args])
        out, err = capsys.readouterr()
        return code, out, err

    return _run
