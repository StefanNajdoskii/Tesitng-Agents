VERDICT: APPROVED

Review round 3. Focus: the round 2 MUST FIX (store file that is not valid UTF-8) in `src/ticketsort/storage.py`. Reviewed: docs/PLAN.md, src/ticketsort/ (storage.py, core.py, cli.py, web.py, errors.py), tests/ (test_non_utf8_store.py, plus the existing corrupt-store tests in test_ticketsort.py and test_web_api.py), reports/test-report.md. No code or tests were edited. No server was left running (the test suite's own servers shut down in fixtures).

## Round 2 MUST FIX: checked, FIXED

`storage.py` `load_store()` (lines 50-64) now has:

```python
    except UnicodeDecodeError as exc:
        raise TicketSortError(f"store file is corrupt: {path} (not valid UTF-8)") from exc
```

- **No crash.** `UnicodeDecodeError` is a `ValueError`, not an `OSError`, so the two `except` clauses do not overlap and the order is fine. It is turned into `TicketSortError`, which `cli.main()` (line 215) catches (exit 1, one `error:` line on stderr) and `web._Handler._run()` (line 479) turns into a 400 JSON `{"error": ...}`.
- **Clear message, consistent.** It uses the same `store file is corrupt: <path> (<reason>)` form as the JSON-decode case right below it and the `_check_shape()` messages, so it meets PLAN Feature 4 criterion 4 (message contains `corrupt`, exit 1).
- **No silent data loss or overwrite.** Every write path in `core.py` (`add_movie`, `remove_movie`, `add_ticket`, `import_tickets`) calls `load_store()` before `save_store()`, so the error is raised before anything is written. I checked this by hand: with a store of bytes `\xff\xfe\x00bad`, `movie add`, `ticket add`, `sort` and `ticket list` all exit 1 with `error: store file is corrupt: ... (not valid UTF-8)`; the file bytes are unchanged afterwards and no `.ticketsort-*.tmp` file is left behind.
- **Tests.** `tests/test_non_utf8_store.py` covers the CLI in-process (exit 1, empty stdout, no traceback), the CLI as a subprocess (one stderr line, file bytes unchanged), and web `GET /api/movies` (400, JSON error containing `corrupt`/`utf-8`). The full suite passes: **233 passed** (`.venv/bin/python.exe -m pytest -q`).

## MUST FIX

None.

## NICE TO HAVE

- **Tests: write commands on a non-UTF-8 store.** The new tests only use read commands (`movie list`, `GET /api/movies`). Writes are safe today (verified by hand above), but nothing stops a future change from calling `save_store()` without loading first. Add `b"\xff\xfe\x00bad"` as a case to the existing `test_f4_4_corrupt_store_every_command_fails_and_file_untouched` in `tests/test_ticketsort.py` (line 453). That test uses `store.write_text(text, ...)`, so it needs a bytes variant (`write_bytes` / `read_bytes`). A matching web case would be a `POST /api/movie/add` that returns 400 and leaves the file bytes unchanged.
- **Tests: the in-process test's assertion is loose.** `test_cli_movie_list_non_utf8_store_exits_1_with_clean_message` accepts `"corrupt" OR "utf-8"`. The plan requires `corrupt`, so assert `"corrupt" in captured.err` (the same applies to the web test at the end of that file).
- **`storage.py` `load_store()`: UTF-8 BOM.** A store saved by an editor that adds a BOM (for example older Notepad) is reported as `store file is corrupt: ... (Unexpected UTF-8 BOM (decode using utf-8-sig) ...)`. That is safe (exit 1, no overwrite) and the message is clear, but `core.import_tickets` already reads with `utf-8-sig`. Reading the store with `encoding="utf-8-sig"` too would accept hand-edited stores and be consistent. `save_store()` would still write plain UTF-8.
- **Carried over from round 2 (still open, none block approval):**
  - `web.py` `_Handler` has no `timeout` attribute, so a client that stops sending in the middle of a body keeps a thread blocked. Add `timeout = 10`.
  - `web.py` `_discard_body()`: a direct API POST over 1 MiB still gets a connection reset instead of the 413 JSON. The page itself cannot send that much.
  - `core.py` `normalize_movie_code` / `normalize_ticket_code`: `.upper()` maps some non-ASCII letters to ASCII (for example `ı` becomes `I`). Reject input when `not raw.isascii()`.
  - `core.py` `validate_title()` accepts control characters (newline, tab), which break the one-line CLI output. Reject `ch < " "`.
  - `storage.py` `_check_shape()` does not check code formats, so a hand-edited lowercase movie key is accepted and its tickets silently end up in UNSORTED.
  - `static/app.js` import: submitting before the FileReader finishes sends empty text. Disable the button until `onload` runs.
  - Tests: `storage._replace_with_retry` and the temp-file cleanup in `save_store()` are not tested directly. Monkeypatch `os.replace` to raise `PermissionError` (a) twice and then succeed, and (b) every time. In case (b) expect `TicketSortError` and no leftover `.ticketsort-*.tmp` file.

## Summary

- MUST FIX: 0.
- The round 2 MUST FIX (non-UTF-8 store gave a traceback) is resolved correctly, matches the other corrupt-store cases, never overwrites the user's file, and has CLI and web tests. 233 tests pass.
