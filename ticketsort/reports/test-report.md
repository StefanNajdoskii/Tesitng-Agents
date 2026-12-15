STATUS: PASS

Full suite `ticketsort/.venv/bin/python.exe -m pytest -q`, run twice:
- Run 1: 233 passed, 0 failed (exit code 0)
- Run 2: 233 passed, 0 failed (exit code 0)
- Totals: 233 passed, 0 failed. Of these, 3 are new in this run.

## Failures

None.

## New tests (tests/test_non_utf8_store.py)

Store file bytes: `b"\xff\xfe\x00bad"` (not valid UTF-8).

- `test_cli_movie_list_non_utf8_store_exits_1_with_clean_message` (other): in-process `cli.main(["--data", ..., "movie", "list"])` returns 1, stdout empty, stderr starts with `error:` and mentions corrupt/UTF-8, no "Traceback".
- `test_cli_movie_list_non_utf8_store_subprocess_no_traceback` (other): runs `python -m ticketsort movie list` in a subprocess; exit code 1, one-line stderr starting with `error:`, no traceback, and the bad file is left unchanged.
- `test_web_get_movies_non_utf8_store_returns_400_json_error` (web.py/static): real server on port 0 in a background thread; GET `/api/movies` returns 400, `application/json` content type, JSON `error` string that mentions corrupt/UTF-8 and has no traceback. Server is shut down in a fixture teardown.

No test was changed or skipped. No file in `src/` was edited. Tests are in `tests/`; the earlier tests in `test_ticketsort.py` and `test_web_api.py` were not modified.

## Acceptance criteria (this run's requirements)

| Criterion | Test | Result |
|---|---|---|
| CLI `movie list` on non-UTF-8 store exits 1 with a clean message | `test_cli_movie_list_non_utf8_store_exits_1_with_clean_message` | PASS |
| CLI `movie list` on non-UTF-8 store: no traceback (real process) | `test_cli_movie_list_non_utf8_store_subprocess_no_traceback` | PASS |
| Web GET `/api/movies` on non-UTF-8 store returns 400 with JSON error | `test_web_get_movies_non_utf8_store_returns_400_json_error` | PASS |

## Notes

- No server is left running. All test servers use port 0 and are shut down in fixture teardown. Port 8771 (the default web port) was not listening when checked after the runs.
- The `.venv` used is `ticketsort/.venv/bin/python.exe`. pytest was already installed there.
