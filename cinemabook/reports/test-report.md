STATUS: PASS

# Test report: cinemabook (core + CLI + web page/API), re-run after web.py fixes

Command: `.venv/bin/python.exe -m pytest -q` (pytest 9.2.0)

Result: **283 passed, 0 failed** (283 tests, about 55 s)

Flakiness check: `tests/test_web.py` was run 3 more times on its own. Each run gave **95 passed, 0 failed**. That covers `test_rejected_posts_always_get_403` (300 refused POSTs per run), which failed almost every run before the fix.

## Defects from the previous report (now fixed)

1. **Refused POSTs sometimes lost their 403 (connection reset).** `web.py` `Handler.do_POST` now reads the request body before it rejects a POST. `test_rejected_posts_always_get_403`, `test_post_wrong_token_changes_nothing` and `test_foreign_origin_forbidden[*]` now pass on every run.
2. **A second server could bind a port already in use (Windows).** The server now binds the port exclusively. `test_web_port_in_use_is_refused` passes: `make_server` raises `OSError` when the port is taken.

## Failures
None.

## Test changes this round
None. The test files are the same as in the previous round. Earlier test corrections (`test_book_bad_input` seat-spec case, and the return-code checks in `test_web_help_exits_0` and `test_web_bad_port_exits_2`) still apply.

## Test files

| File | What it covers |
|---|---|
| tests/conftest.py | `db`, `dune_db` and `run` fixtures; unsets `CINEMABOOK_DB` |
| tests/test_money.py, test_db.py, test_movies.py, test_screenings.py, test_seatmap.py, test_booking.py, test_cancel.py, test_report.py, test_cli.py | Core and CLI (Features 1 to 6, cross-cutting) |
| tests/test_web.py | Web page and API. The server runs in a thread on port 0 and is shut down and joined in teardown. One subprocess test is killed in `finally`. |

## Acceptance criteria

### Core and CLI (Features 1-6, cross-cutting)
All 46 rows pass (test_cli, test_movies, test_screenings, test_seatmap, test_booking, test_cancel, test_report, test_money, test_db).

### Web page

| Criterion | Test(s) | Result |
|---|---|---|
| W1 `/` is HTML with a real `api-token`; `/app.css`, `/app.js` are 200 | test_index_has_token, test_static_assets | pass |
| W2 movie add 200 / duplicate 400 `already exists` / blank 400 | test_movie_add_and_list, test_movie_add_bad_types | pass |
| W3 `GET /api/movies` | test_movie_add_and_list | pass |
| W4 screening add, default and custom prices | test_screening_add_defaults_and_custom | pass |
| W5 screening add bad input gives 400 | test_screening_add_bad_input[*] (20 cases) | pass |
| W6 `/api/screenings` capacity/free, filter, bad filter 400 | test_screenings_list_and_filter | pass |
| W7 `/api/seats` 5x8 all free | test_seats_map | pass |
| W8 book via API, seats then shown booked | test_book_via_api | pass |
| W9 double booking rejected; other bad booking input 400 | test_double_booking_rejected, test_book_bad_input[*] | pass |
| W10 `/api/bookings` | test_bookings_list | pass |
| W11 `/api/report` | test_report | pass |
| W12 cancel 200 / repeat 400 / report back to 0 | test_cancel, test_cancel_bad_input[*] | pass |
| W13 bad query 400 with `error`; `/api/nope` 404 | test_bad_get_queries[*], test_unknown_paths, test_get_on_post_route_is_404 | pass |
| W14 missing/wrong token 403 and nothing changes; foreign Origin 403; foreign Host 403 | test_post_without_token_forbidden, test_post_wrong_token_changes_nothing, test_rejected_posts_always_get_403, test_foreign_origin_forbidden[*], test_local_origin_allowed, test_foreign_host_forbidden, test_foreign_host_does_not_leak_token | pass |
| W15 body over 20 KB 413; invalid JSON/array 400; no traceback | test_oversized_body_413, test_bad_json_400[*], test_empty_body_400, test_body_just_under_limit_is_parsed | pass |
| W16 API and CLI share the db | test_api_and_cli_share_db, test_core_data_visible_in_api, test_web_subprocess_end_to_end | pass |
| W17 `web --help` exits 0; `--port`/`--no-browser` wiring; port problems give a clean error | test_web_help_exits_0, test_web_command_calls_run, test_web_bad_port_exits_2, test_web_port_in_use_cli_message, test_web_port_in_use_is_refused | pass |

## Housekeeping
- After the runs, no server started by the tests is still listening.
- PID 1860 (`cinemabook web --port 49387`) and the dashboard server (PID 25928, port 8765) were not started by me, so I did not touch them.
