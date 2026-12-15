VERDICT: APPROVED

# RecipeBox review (round 2)

Scope: `docs/PLAN.md`, all of `src/recipebox/` (with a focus on the changes since round 1 in `web.py` and `models.py`), `tests/`, and `reports/test-report.md`. I ran the full suite with `.venv/bin/python.exe -m pytest -q`: **362 passed**.

## Round 1 MUST FIX items

### 1. Busy port on Windows (`web.py` `make_server`): RESOLVED
`make_server` now uses `_Server(ThreadingHTTPServer)` with `allow_reuse_address = os.name != "nt"`, and `server_bind()` sets `SO_EXCLUSIVEADDRUSE` on Windows before binding. `daemon_threads = True` is kept. The new tests cover:
- a second `make_server` on the same port raises `OSError`, both while the first server is idle and while it is serving;
- `recipebox web --no-browser --port <busy>` exits 1 with `Error: could not start the web server on port ...` and no traceback, both in-process and as a real subprocess.

On non-Windows systems `SO_REUSEADDR` stays on, which is the correct behavior there (it does not allow two listeners on the same port).

### 2. Invalid values in the data file (`models.py` `from_dict`): RESOLVED
`Recipe.from_dict` rejects `servings < 1` (after the existing int/bool check). `Ingredient.from_dict` rejects non-finite and `<= 0` quantities (after the bool/number check, so `math.isfinite` never gets a non-number). `storage.load_recipes` turns these into `StorageError("could not read ...: invalid format (...)")`. As a result the CLI exits 1 with a clean `Error:` line and the API returns 400. Tests cover servings 0 and -1, quantity 0, negative, NaN and Infinity, at the model, storage, CLI and web levels.

## New change: `do_POST` reads the body before early replies
I checked this change and it is correct.
- The body is read only when `0 < Content-Length <= MAX_BODY`, so memory stays capped at 20 KB.
- When the length is missing or invalid, negative, or too large, the body is not read and `close_connection = True` is set, so a later request on the same keep-alive connection cannot be confused with leftover body bytes.
- Host, Origin and token checks still run before any JSON parsing or business logic. Reading up to 20 KB before the Host check is harmless.
- The order of the error replies is the same as before: 403 for Host/Origin/token, then 400 for a bad Content-Length, then 413.

## MUST FIX

None.

## NICE TO HAVE

- `src/recipebox/web.py` `Handler`: set a class attribute `timeout = 15` (supported by `StreamRequestHandler`). Right now a client that sends `Content-Length: 20000` and then stops sending keeps one handler thread blocked in `rfile.read` forever. This only affects the local machine, and the threading server keeps serving other requests, so it is not a blocker.
- `src/recipebox/core.py` `scale_recipe` / `shopping_list`: very large but finite values overflow to infinity. For example, a file with `"quantity": 1e308` followed by `scale x 1000000` prints `- inf g a` with exit 0. Consider rejecting a non-finite result in `scale_recipe` (`ValueError("quantity is too large")`), or capping quantities in `Ingredient.from_dict` and `parse_ingredient`.
- `src/recipebox/models.py` `Ingredient.from_dict`: you could also reject unknown units here (`units.normalize_unit(unit) is None` while `unit` is not empty). Then a hand-edited file with `"unit": "oz"` fails at load time instead of only in `shop`.
- Carried over from round 1, still open and still optional:
  - `cli.main()` has no last-resort `except Exception` that prints `Error: unexpected problem: ...`.
  - The servings/people error message is built in both `cli.py` and `web._people`.
  - `_not_found` / `_get_recipe` are duplicated in `cli.py` and `web.py`. A `core.get_recipe` would remove the duplicate.
  - `web.run()`: the browser `threading.Timer` should have `daemon = True`.
  - `static/app.js` `findRecipe` uses `toLowerCase()`, while the server uses `casefold()`.
  - Chunked POSTs (no Content-Length) are read as an empty body. Returning 411 would be clearer.
  - `storage.load_recipes`: there is a small race between `exists()` and `read_text`. Catching `FileNotFoundError` would close it.
