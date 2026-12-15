STATUS: PASS

# RecipeBox test report

- Command: `.venv/bin/python.exe -m pytest -q`
- Result (final run): **362 passed, 0 failed** (about 66 s). The suite was run 3 times in full: 362/362, 362/362, and once 360 passed / 2 failed because of an intermittent connection reset (see "Flaky" below).
- New this round (59 tests) for the two MUST FIX items in `reports/review.md`:
  - `tests/test_storage.py`: `test_load_rejects_invalid_values` (servings 0, -1; quantity 0, -5, NaN, Infinity -> `StorageError("could not read ...: invalid format (...)")`, file unchanged), `test_cli_invalid_values_exit_1` (same 6 files x `list`/`show`/`scale`/`shop` -> exit 1, `Error: could not read ...`, no traceback, empty stdout), `test_models_reject_servings_and_quantity_directly` (also checks servings 1 and quantity 0.001 are still accepted).
  - `tests/test_web.py`: `test_w12_second_make_server_same_port_raises`, `test_w12_busy_port_still_raises_while_first_is_serving`, `test_w12_cli_busy_port_in_process` (real `cli.main(["web","--no-browser","--port",<busy>])`; `serve_forever` is patched to return at once so a regression fails instead of hanging), `test_w12_cli_busy_port_subprocess` (`python -m recipebox web --no-browser --port <busy>` with `timeout=30`; exits 1, stderr starts with `Error: could not start the web server on port <p>`), `test_w10_invalid_values_in_file_give_400` (servings 0/-1, quantity 0/NaN x 6 endpoints -> 400 `could not read ... invalid format`, not 500, file unchanged).
  - Every server started by these tests is closed in a `finally` block (`shutdown()` + `server_close()` + `join(timeout=5)`).

## Test files
- `tests/conftest.py`: fixtures `db` (temp JSON via `RECIPEBOX_FILE`, cwd moved to tmp), `run` (calls `cli.main` and captures output), `pancakes`, `omelette`.
- `tests/test_units.py`: unit aliases, families, `to_base`, `pretty`, `format_quantity`.
- `tests/test_core.py`: parsing, add/find/delete, scaling, shop specs, shopping list.
- `tests/test_storage.py`: path resolution, round trip, JSON format, atomic save, invalid JSON, bad structure.
- `tests/test_cli.py`: every CLI acceptance example with exact output and exit codes, plus `python -m recipebox`.
- `tests/test_web.py`: starts `web.make_server(path, port=0)` in a background thread per test (fixture `server`), calls it with `urllib`, and always runs `shutdown()` + `server_close()` in a `finally` block. No server is left running.

## Failures
None in the final run.

### Flaky (seen once in 3 full runs; not caused by this round's changes)
- `test_web.py::test_w11_bad_token[wrong-token]` and `test_web.py::test_w11_foreign_origin[null]` failed once with `ConnectionAbortedError: [WinError 10053]` while the client was reading the response. Expected: a 403 JSON response. They passed in the other 2 full runs and in 8 more targeted runs of the 403 tests.
- Likely cause: `src/recipebox/web.py`, `Handler.do_POST` sends 403 (Host / Origin / token checks) **before reading the request body**, then closes the connection. On Windows, closing a socket that still has unread data sends a TCP reset, which can arrive before the client has read the 403. A browser with a stale token could then show a network error instead of "missing or invalid token; reload the page". Suggested fix (coder): read and discard the body (up to `MAX_BODY`) before sending an early 4xx, or call `self.connection.shutdown(socket.SHUT_WR)` after the response is written. The tests were not changed.

## Acceptance criteria: web page (W1-W12)

| Criterion | Test(s) in `tests/test_web.py` | Result |
|---|---|---|
| W1 `GET /` HTML with real token in `<meta name="token">`, no `{{TOKEN}}` | test_w1_index_has_real_token | pass |
| W1 `/app.css`, `/app.js` return 200 | test_w1_static_assets | pass |
| W1 unknown path -> 404 JSON | test_w1_unknown_path_404_json, test_w1_unknown_post_path_404 | pass |
| W2 add Pancakes -> 200, exact ingredients, file updated, CLI `list` shows it | test_w2_add_pancakes | pass |
| W2 servings as string `"2"` (+ notes stored) | test_w2_servings_as_string_and_notes | pass |
| W3 duplicate `pancakes` -> 400 exact message, file unchanged | test_w3_duplicate | pass |
| W4 servings 0 / "x" / true (and -1, 1.5, null, "", list, missing) -> 400 | test_w4_bad_servings, test_w4_missing_servings | pass |
| W4 ingredients `[]` / blanks -> 400 `at least one ingredient is required` | test_w4_no_ingredients | pass |
| W4 `["abc flour"]` -> 400 exact invalid quantity message | test_w4_invalid_quantity_message | pass |
| W4 `["200 g"]` -> 400 | test_w4_missing_ingredient_name | pass |
| W4 missing / blank / non-text name -> 400 | test_w4_bad_name | pass |
| W5 no file -> `{"recipes": []}`, file not created | test_w5_empty_list_does_not_create_file | pass |
| W5 order Omelette, Pancakes; recipe shape includes `lines` | test_w5_sorted, test_w5_sees_cli_changes | pass |
| W6 `?name=PANCAKES` case-insensitive | test_w6_get_recipe_case_insensitive | pass |
| W6 `?name=Unknown` -> 400 exact not-found message | test_w6_unknown, test_w6_missing_name | pass |
| W7 scale pancakes 3 -> from 2, to 3, exact lines; stored recipe unchanged | test_w7_scale | pass |
| W7 people 0 / x (and -1, 1.5, empty) -> 400; unknown -> 400 not found | test_w7_bad_people, test_w7_unknown | pass |
| W8 shop Pancakes + Omelette -> recipe_count 2, exact lines | test_w8_shop | pass |
| W8 Pancakes:4 + Omelette -> exact lines | test_w8_shop_scaled | pass |
| W8 Pancakes:0, Pancakes:x, unknown, no spec -> 400 | test_w8_bad_specs, test_w8_unknown_message | pass |
| W9 delete pancakes -> `{"deleted":"Pancakes"}`, gone from file; again -> 400 not found | test_w9_delete, test_w9_delete_bad_name | pass |
| W10 invalid JSON file -> every endpoint 400 `could not read <path>: invalid JSON`, file unchanged | test_w10_invalid_json_file (6 endpoints) | pass |
| W11 POST without / with wrong token -> 403, nothing saved | test_w11_bad_token, test_w11_bad_token_does_not_delete | pass |
| W11 `Origin: http://evil.com` (and other foreign origins) -> 403; same origin allowed | test_w11_foreign_origin, test_w11_same_origin_allowed | pass |
| W11 `Host: evil.com` -> 403 (GET and POST) | test_w11_foreign_host | pass |
| W11 body over 20 KB -> 413; 19 KB accepted | test_w11_body_too_large, test_w11_body_just_under_limit_ok | pass |
| W11 body not JSON / not an object / bad UTF-8 -> 400 | test_w11_body_not_json_object | pass |
| W11 listens on 127.0.0.1 only; token random per start | test_w11_listens_on_localhost_only, test_w11_token_is_random_per_start | pass |
| W12 `web --port 99999` (and -1) -> error, exit 1 | test_w12_bad_port | pass |
| W12 `web` uses same file rules (env / `--file`), default port 8770, `--no-browser` | test_w12_web_uses_same_file_rules | pass |
| W12 server start failure (OSError) -> `Error: could not start...`, exit 1 | test_w12_server_start_failure_is_user_error | pass |
| W12 second `make_server` on a busy port raises `OSError` (review MUST FIX 1) | test_w12_second_make_server_same_port_raises, test_w12_busy_port_still_raises_while_first_is_serving | pass |
| W12 `recipebox web --no-browser --port <busy>` -> `Error: could not start the web server on port ...`, exit 1 | test_w12_cli_busy_port_in_process, test_w12_cli_busy_port_subprocess | pass |
| W10 data file with servings 0/-1 or quantity 0/NaN -> 400 `could not read ...` (not 500) on every endpoint (review MUST FIX 2) | test_w10_invalid_values_in_file_give_400 (24 cases) | pass |
| W12 other CLI commands unchanged | test_w12_other_commands_unchanged + all of `tests/test_cli.py` | pass |
| No tracebacks leak to the client | test_errors_never_leak_traceback | pass |

## Acceptance criteria: CLI and core (F1-F6, unchanged from last round)

| Criterion | Test(s) | Result |
|---|---|---|
| F1 add Pancakes prints message, JSON has 3 ingredients | test_cli::test_add_pancakes, test_storage::test_saved_json_format | pass |
| F1 duplicate (case-insensitive) -> error, exit 1, file unchanged | test_cli::test_add_duplicate_case_insensitive, test_core::test_add_recipe_duplicate_case_insensitive | pass |
| F1 servings 0 / non-integer -> exit 1 | test_cli::test_add_bad_servings, test_core::test_add_recipe_bad_servings | pass |
| F1 no --ingredient -> exit 1 | test_cli::test_add_requires_ingredient | pass |
| F1 "abc flour" -> exact invalid quantity message | test_cli::test_add_invalid_quantity_message, test_core::test_parse_ingredient_invalid_quantity_message | pass |
| F1 "1 1/2 cups milk" -> 1.5 cup milk | test_cli::test_add_mixed_number_cups, test_core::test_parse_ingredient_valid | pass |
| F1 "200 g" (no name) -> exit 1 | test_cli::test_add_missing_ingredient_name, test_core::test_parse_ingredient_invalid | pass |
| F2 empty list -> "No recipes yet." | test_cli::test_list_empty | pass |
| F2 list sorted case-insensitively, line format | test_cli::test_list_sorted_case_insensitive | pass |
| F2 show output (+ Notes line when set) | test_cli::test_show_pancakes, test_cli::test_add_with_notes_and_show | pass |
| F2 show Unknown -> not found, exit 1 | test_cli::test_show_unknown | pass |
| F3 delete prints message, recipe gone | test_cli::test_delete, test_core::test_delete_recipe | pass |
| F3 delete missing -> not found, exit 1 | test_cli::test_delete_missing, test_core::test_delete_recipe_missing | pass |
| F4 scale pancakes 3 | test_cli::test_scale_up, test_core::test_scale_recipe_up | pass |
| F4 scale pancakes 1 | test_cli::test_scale_down, test_core::test_scale_recipe_down | pass |
| F4 3 servings, 1 cup -> 0.33 cup milk | test_cli::test_scale_thirds, test_core::test_scale_recipe_thirds_keeps_unit | pass |
| F4 bad PEOPLE / unknown recipe -> exit 1 | test_cli::test_scale_bad_people, test_cli::test_scale_unknown, test_core::test_scale_recipe_bad_people | pass |
| F4 stored recipe unchanged | test_cli::test_scale_does_not_change_stored, test_core::test_scale_recipe_does_not_change_original | pass |
| F5 shop Pancakes Omelette | test_cli::test_shop_basic, test_core::test_shopping_list_basic | pass |
| F5 shop Pancakes:4 Omelette | test_cli::test_shop_scaled, test_core::test_shopping_list_scaled | pass |
| F5 800 g + 0.5 kg -> 1.3 kg | test_cli::test_shop_kg, test_core::test_shopping_list_kg_combination | pass |
| F5 200 g + 1 cup sugar -> two lines | test_cli::test_shop_separate_families, test_core::test_shopping_list_different_families_stay_separate | pass |
| F5 unknown recipe -> exit 1, nothing on stdout | test_cli::test_shop_unknown_prints_nothing | pass |
| F5 bad PEOPLE in SPEC -> exit 1 | test_cli::test_shop_bad_people, test_core::test_parse_shop_spec_invalid | pass |
| F5 same recipe twice counted twice | test_cli::test_shop_same_recipe_twice, test_core::test_shopping_list_same_recipe_twice | pass |
| F6 --file writes to that file | test_cli::test_file_option | pass |
| F6 RECIPEBOX_FILE is read | test_cli::test_env_var, test_storage::test_resolve_path_env | pass |
| F6 --file wins over env | test_cli::test_file_option_wins_over_env, test_storage::test_resolve_path_cli_wins | pass |
| F6 default ./recipes.json | test_cli::test_default_file_in_cwd, test_storage::test_resolve_path_default | pass |
| F6 missing file = empty, list does not create it | test_cli::test_list_missing_file_not_created, test_storage::test_load_missing_file_is_empty | pass |
| F6 invalid JSON -> exact error, exit 1, file unchanged | test_cli::test_invalid_json_file (all 6 commands), test_storage::test_load_invalid_json | pass |
| F6 / A7 data file with servings 0 or -1, quantity 0, <0, NaN or Infinity -> `StorageError`; CLI exit 1 with `Error: could not read ...`, no traceback (review MUST FIX 2) | test_storage::test_load_rejects_invalid_values, test_storage::test_cli_invalid_values_exit_1, test_storage::test_models_reject_servings_and_quantity_directly | pass |
| F6 round trip save/load equal | test_storage::test_round_trip | pass |
| A4 JSON format (version, indent=2, ensure_ascii=False) | test_storage::test_saved_json_format | pass |
| A9 units and aliases | test_units::test_normalize_unit_known/unknown, test_unit_family, test_to_base | pass |
| A10 pretty units (kg / l) | test_units::test_pretty, test_core::test_shopping_list_liter_combination | pass |
| A12 format_quantity | test_units::test_format_quantity | pass |
| A14 sort by name then family (count, mass, volume) | test_core::test_shopping_list_family_order_count_mass_volume | pass |
| A15 argparse usage errors exit 2 | test_cli::test_argparse_usage_error_exit_2, test_web::test_w12_non_integer_port_is_usage_error | pass |
| Atomic save leaves no temp files, creates parent folders | test_storage::test_save_leaves_no_temp_files, test_storage::test_save_creates_parent_folders | pass |
| Entry point `python -m recipebox` | test_cli::test_python_dash_m | pass |

## Edge cases covered
CLI/core: empty/whitespace ingredient text, zero/negative quantities, `1/0`, comma decimals, unicode fractions, `nan`/`inf`, bad JSON structure, unicode names, scaling by 1,000,000, empty shopping list, `Pancakes:` / `:3` specs.
Web: wrong JSON types for every field (servings as bool/float/list/null, ingredients as string/numbers, name as number/list), unicode recipe names in query strings, path traversal attempt (`/../pyproject.toml`), Origin `null` / `https://127.0.0.1` / `http://127.0.0.1.evil.com`, invalid UTF-8 body, body just under the 20 KB limit, delete with a wrong token leaves data intact, data written by the CLI is visible to the API.

## Notes
- The earlier note about `SO_REUSEADDR` letting a second server bind on Windows is resolved: `web._Server` now refuses a busy port, and real busy-port tests (in-process and subprocess) were added. The older monkeypatched test `test_w12_server_start_failure_is_user_error` is kept.
- No test was skipped or removed. No files in `src/` were changed.
