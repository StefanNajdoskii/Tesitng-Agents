"""Loading and saving recipes as JSON."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .models import Recipe

ENV_VAR = "RECIPEBOX_FILE"
DEFAULT_FILE = "recipes.json"
FORMAT_VERSION = 1


class StorageError(Exception):
    """Raised when the recipe file cannot be read or written."""


def resolve_path(cli_path: str | None) -> Path:
    """Pick the JSON file: CLI option, then $RECIPEBOX_FILE, then ./recipes.json."""
    if cli_path:
        return Path(cli_path)
    env_path = os.environ.get(ENV_VAR)
    if env_path:
        return Path(env_path)
    return Path.cwd() / DEFAULT_FILE


def load_recipes(path: Path) -> list[Recipe]:
    """Load recipes from ``path``. A missing file means no recipes.

    Raises StorageError on unreadable files, invalid JSON or a bad structure.
    """
    path = Path(path)
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise StorageError(f"could not read {path}: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise StorageError(f"could not read {path}: invalid JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("recipes"), list):
        raise StorageError(f"could not read {path}: invalid format")
    try:
        return [Recipe.from_dict(r) for r in data["recipes"]]
    except ValueError as exc:
        raise StorageError(f"could not read {path}: invalid format ({exc})") from exc


def save_recipes(path: Path, recipes: list[Recipe]) -> None:
    """Save recipes to ``path`` atomically (temp file in same folder + os.replace)."""
    path = Path(path)
    data = {"version": FORMAT_VERSION, "recipes": [r.to_dict() for r in recipes]}
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            os.replace(tmp_name, path)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise StorageError(f"could not write {path}: {exc}") from exc
