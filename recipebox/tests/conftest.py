"""Shared fixtures for RecipeBox tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from recipebox import cli


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temp JSON path used via RECIPEBOX_FILE; cwd moved to tmp_path too."""
    path = tmp_path / "recipes.json"
    monkeypatch.setenv("RECIPEBOX_FILE", str(path))
    monkeypatch.chdir(tmp_path)
    return path


@pytest.fixture
def run(capsys):
    """Run the CLI and return (code, stdout, stderr)."""
    def _run(*argv: str):
        code = cli.main(list(argv))
        out, err = capsys.readouterr()
        return code, out, err
    return _run


@pytest.fixture
def pancakes(db, run):
    code, _, _ = run("add", "Pancakes", "--servings", "2",
                     "--ingredient", "200 g flour", "--ingredient", "2 eggs",
                     "--ingredient", "300 ml milk")
    assert code == 0
    return db


@pytest.fixture
def omelette(pancakes, run):
    code, _, _ = run("add", "Omelette", "--servings", "1",
                     "--ingredient", "3 eggs", "--ingredient", "50 ml milk",
                     "--ingredient", "1 tbsp butter")
    assert code == 0
    return pancakes


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
