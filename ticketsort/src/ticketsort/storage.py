"""Store file handling: path resolution, loading and atomic saving of the JSON store."""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from ticketsort.errors import TicketSortError

DEFAULT_STORE_NAME = "ticketsort-data.json"
ENV_VAR = "TICKETSORT_DATA"
REPLACE_ATTEMPTS = 10
REPLACE_DELAY_SECONDS = 0.1


def empty_store() -> dict[str, Any]:
    """Return a new empty store dict."""
    return {"movies": {}, "tickets": []}


def resolve_store_path(flag_value: str | None) -> Path:
    """Pick the store path: the --data flag, then the TICKETSORT_DATA variable, then the default."""
    if flag_value:
        return Path(flag_value)
    env_value = os.environ.get(ENV_VAR, "").strip()
    if env_value:
        return Path(env_value)
    return Path(DEFAULT_STORE_NAME)


def _check_shape(data: Any) -> None:
    """Raise TicketSortError if the decoded JSON does not have the expected store shape."""
    if not isinstance(data, dict):
        raise TicketSortError("store file is corrupt: top level must be a JSON object")
    movies = data.get("movies")
    tickets = data.get("tickets")
    if not isinstance(movies, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in movies.items()
    ):
        raise TicketSortError("store file is corrupt: 'movies' must be an object of code to title")
    if not isinstance(tickets, list) or not all(isinstance(t, str) for t in tickets):
        raise TicketSortError("store file is corrupt: 'tickets' must be a list of strings")


def load_store(path: Path) -> dict[str, Any]:
    """Load the store from disk. A missing file gives an empty store and is not created."""
    if not path.exists():
        return empty_store()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TicketSortError(f"could not read store file {path}: {exc.strerror or exc}") from exc
    except UnicodeDecodeError as exc:
        raise TicketSortError(f"store file is corrupt: {path} (not valid UTF-8)") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TicketSortError(f"store file is corrupt: {path} ({exc})") from exc
    _check_shape(data)
    return data


def _replace_with_retry(src: str, dst: Path) -> None:
    """Call os.replace, retrying briefly on PermissionError (Windows can lock the target for a moment).

    Raises the last PermissionError if every attempt fails.
    """
    for attempt in range(1, REPLACE_ATTEMPTS + 1):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS:
                raise
            time.sleep(REPLACE_DELAY_SECONDS)


def save_store(path: Path, data: dict[str, Any]) -> None:
    """Write the store atomically: write a temp file in the same folder, then replace the store file."""
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp_name: str | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=".ticketsort-", suffix=".tmp"
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        _replace_with_retry(tmp_name, path)
        tmp_name = None
    except OSError as exc:
        raise TicketSortError(f"could not write store file {path}: {exc.strerror or exc}") from exc
    finally:
        if tmp_name is not None and os.path.exists(tmp_name):
            os.unlink(tmp_name)
