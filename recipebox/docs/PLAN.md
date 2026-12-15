# RecipeBox: Plan

## Goal
RecipeBox is a small command-line app for home cooks. You save recipes (name, servings, ingredients with quantity and unit) in a local JSON file. You can scale any recipe to a different number of people and build one combined shopping list from several recipes. All logic lives in plain Python functions so a web page can call them later.

## Assumptions
1. **Python 3.10+, standard library only.** CLI uses `argparse`, storage uses `json`, models use `dataclasses`.
2. **Entry point**: `recipebox` console script (defined in `pyproject.toml`) and `python -m recipebox`.
3. **JSON file location**, in priority order:
   1. global CLI option `--file PATH` (placed before the subcommand, e.g. `recipebox --file my.json list`),
   2. environment variable `RECIPEBOX_FILE`,
   3. default `recipes.json` in the current working directory.
   A missing file means "no recipes yet" (empty list). The file is created on first save. Parent folders are created if needed.
4. **JSON format**: `{"version": 1, "recipes": [ {"name": str, "servings": int, "ingredients": [{"name": str, "quantity": float, "unit": str}], "notes": str} ]}`. `unit` is `""` for countable items (e.g. eggs). Written with `indent=2`, `ensure_ascii=False`, UTF-8.
5. **Invalid JSON** in the file: commands print `Error: could not read <path>: invalid JSON` to stderr and exit with code 1. The file is never overwritten in that case.
6. **Recipe names are unique, case-insensitive** (`Pancakes` == `pancakes`). Lookups are case-insensitive and trim whitespace. The stored name keeps the original casing.
7. **Servings** must be an integer >= 1. **Quantities** must be > 0.
8. **Ingredient text format** on the CLI: `"QTY [UNIT] NAME"`, e.g. `"200 g flour"`, `"2 eggs"`, `"1/2 cup milk"`, `"1 1/2 tbsp sugar"`, `"0.5 l water"`.
   - QTY is an integer, decimal (`.` separator), simple fraction `a/b`, or mixed number `a b/c`.
   - The token after QTY is treated as UNIT only if it is a known unit (see 9, case-insensitive); otherwise it is the start of NAME and unit is `""`.
   - NAME is required. Ingredient names are stored trimmed and lowercased.
   - Bad input raises `ValueError` with a clear message; CLI prints `Error: <message>` and exits 1.
9. **Known units and conversion** (`units.py`):
   - Mass, base `g`: `g`=1, `kg`=1000.
   - Volume, base `ml`: `ml`=1, `l`=1000, `tsp`=5, `tbsp`=15, `cup`=240.
   - Count: `""` (no unit), also `pcs` (treated as `""`).
   - Aliases normalized on input: `gram/grams`->`g`, `kilogram/kilograms`->`kg`, `liter/liters/litre/litres`->`l`, `teaspoon/teaspoons`->`tsp`, `tablespoon/tablespoons`->`tbsp`, `cups`->`cup`, `pc/piece/pieces`->`pcs`->`""`.
   - Any other unit is not accepted as a unit (it becomes part of the name). So `"1 pinch salt"` -> qty 1, unit `""`, name `"pinch salt"`.
10. **Combining shopping list items**: items are grouped by (ingredient name, unit family). Within a family, quantities are converted to the base unit and summed. Then the total is shown in a "nice" unit: mass >= 1000 g shown as kg, else g; volume >= 1000 ml shown as l, else ml (tsp/tbsp/cup inputs end up in ml). Count items are just summed. The same name in different families (e.g. `200 g sugar` and `1 cup sugar`) stays as two separate lines; we never guess densities.
11. **Scaling**: factor = target_servings / recipe.servings; every quantity is multiplied by the factor. Scaling does not change the stored recipe. Units are kept as stored in scaled output (no unit conversion when scaling).
12. **Number display**: quantities are rounded to 2 decimals and trailing zeros removed (`2.0` -> `2`, `0.50` -> `0.5`, `0.3333` -> `0.33`). One shared function `format_quantity(q: float) -> str`.
13. **Ingredient line display**: `"<qty> <unit> <name>"`, or `"<qty> <name>"` when unit is `""` (e.g. `200 g flour`, `2 eggs`).
14. **Shopping list order**: sorted alphabetically by ingredient name, then by family (count, mass, volume).
15. Exit codes: 0 on success, 1 on any user error (not found, duplicate, invalid input, bad file). argparse usage errors keep their default code 2.

## Features

### F1. Add a recipe
`recipebox add NAME --servings N --ingredient "TEXT" [--ingredient "TEXT" ...] [--notes TEXT]`
- `recipebox add Pancakes --servings 2 --ingredient "200 g flour" --ingredient "2 eggs" --ingredient "300 ml milk"` prints `Added recipe 'Pancakes' (2 servings, 3 ingredients).` and the JSON file now contains that recipe with ingredients `{"name":"flour","quantity":200,"unit":"g"}`, `{"name":"eggs","quantity":2,"unit":""}`, `{"name":"milk","quantity":300,"unit":"ml"}`.
- Adding `pancakes` again prints `Error: recipe 'pancakes' already exists` to stderr, exit code 1, file unchanged.
- `--servings 0` or a non-integer -> error, exit 1.
- At least one `--ingredient` is required; none -> error, exit 1.
- `--ingredient "abc flour"` -> `Error: invalid quantity 'abc' in 'abc flour'`, exit 1.
- `--ingredient "1 1/2 cups milk"` is stored as quantity 1.5, unit `cup`, name `milk`.
- `--ingredient "200 g"` (no name) -> error, exit 1.

### F2. List and show recipes
`recipebox list` and `recipebox show NAME`
- With no recipes, `list` prints `No recipes yet.`
- `list` prints one line per recipe, sorted by name case-insensitively: `Pancakes (2 servings, 3 ingredients)`.
- `show pancakes` prints:
  ```
  Pancakes (2 servings)
  - 200 g flour
  - 2 eggs
  - 300 ml milk
  ```
  followed by `Notes: <notes>` on its own line if notes are not empty.
- `show Unknown` prints `Error: recipe 'Unknown' not found` to stderr, exit 1.

### F3. Delete a recipe
`recipebox delete NAME`
- `delete pancakes` prints `Deleted recipe 'Pancakes'.` and the recipe is gone from the file.
- Deleting a missing recipe -> `Error: recipe '<name>' not found`, exit 1.

### F4. Scale a recipe
`recipebox scale NAME PEOPLE`
- For Pancakes (2 servings), `scale pancakes 3` prints:
  ```
  Pancakes (scaled from 2 to 3 servings)
  - 300 g flour
  - 3 eggs
  - 450 ml milk
  ```
- `scale pancakes 1` shows `100 g flour`, `1 eggs`, `150 ml milk`.
- A recipe with 3 servings and `1 cup milk`, scaled to 1, shows `0.33 cup milk`.
- PEOPLE < 1 or non-integer -> error, exit 1. Unknown recipe -> not-found error, exit 1.
- The stored recipe is unchanged after scaling.

### F5. Combined shopping list
`recipebox shop SPEC [SPEC ...]` where SPEC is `NAME` (use the recipe's own servings) or `NAME:PEOPLE` (scale that recipe first).
- Given Pancakes (2 servings: `200 g flour`, `2 eggs`, `300 ml milk`) and Omelette (1 serving: `3 eggs`, `50 ml milk`, `1 tbsp butter`), `shop Pancakes Omelette` prints:
  ```
  Shopping list (2 recipes)
  - 15 ml butter
  - 5 eggs
  - 200 g flour
  - 350 ml milk
  ```
- `shop Pancakes:4 Omelette` prints `- 7 eggs`, `- 400 g flour`, `- 650 ml milk`, `- 15 ml butter` (sorted as above).
- `800 g flour` + `0.5 kg flour` combine to `1.3 kg flour`.
- `200 g sugar` + `1 cup sugar` give two lines: `- 200 g sugar` and `- 240 ml sugar`.
- Unknown recipe in any SPEC -> not-found error, exit 1, nothing printed to stdout.
- Bad PEOPLE in SPEC (e.g. `Pancakes:0`, `Pancakes:x`) -> error, exit 1.
- The same recipe listed twice is counted twice.

### F6. Configurable storage file
- `recipebox --file C:/tmp/a.json add ...` writes to that file; `RECIPEBOX_FILE=C:/tmp/b.json recipebox list` reads that file; `--file` wins over the env var; with neither set, `./recipes.json` is used.
- A non-existent file behaves as empty; `list` prints `No recipes yet.` and does not create the file.
- A file with invalid JSON -> `Error: could not read <path>: invalid JSON`, exit 1, file unchanged.
- Round trip: recipes saved and loaded again are equal (`load_recipes(path) == recipes` after `save_recipes(path, recipes)`).

## Public Python API (for the CLI and the future web page)
The CLI must only parse arguments, call these functions and print results. Names and signatures are fixed:

`src/recipebox/models.py`
- `@dataclass Ingredient(name: str, quantity: float, unit: str = "")`, with `to_dict()` / `from_dict(d)`.
- `@dataclass Recipe(name: str, servings: int, ingredients: list[Ingredient], notes: str = "")`, with `to_dict()` / `from_dict(d)`.

`src/recipebox/units.py`
- `normalize_unit(text: str) -> str | None`: canonical unit (`"g"`, `"ml"`, `""`, ...) or `None` if not a known unit.
- `unit_family(unit: str) -> str`: `"mass"`, `"volume"` or `"count"`.
- `to_base(quantity: float, unit: str) -> tuple[float, str]`: e.g. `(1.5, "kg") -> (1500.0, "g")`.
- `pretty(quantity_in_base: float, base_unit: str) -> tuple[float, str]`: e.g. `(1300, "g") -> (1.3, "kg")`.
- `format_quantity(q: float) -> str`.

`src/recipebox/core.py`
- `parse_quantity(text: str) -> float` (raises `ValueError`).
- `parse_ingredient(text: str) -> Ingredient` (raises `ValueError`).
- `format_ingredient(ing: Ingredient) -> str`.
- `find_recipe(recipes: list[Recipe], name: str) -> Recipe | None`.
- `add_recipe(recipes, recipe) -> list[Recipe]` (raises `ValueError` on duplicate or invalid servings/quantities; returns new list).
- `delete_recipe(recipes, name) -> tuple[list[Recipe], Recipe]` (raises `KeyError` if missing).
- `scale_recipe(recipe: Recipe, people: int) -> Recipe` (new object; raises `ValueError` if people < 1).
- `parse_shop_spec(text: str) -> tuple[str, int | None]`.
- `shopping_list(items: list[tuple[Recipe, int | None]]) -> list[Ingredient]`: combined, converted and sorted as in Assumptions 10 and 14.

`src/recipebox/storage.py`
- `resolve_path(cli_path: str | None) -> pathlib.Path`.
- `load_recipes(path: Path) -> list[Recipe]` (raises `StorageError` on invalid JSON / bad structure).
- `save_recipes(path: Path, recipes: list[Recipe]) -> None` (write to a temp file in the same folder, then `os.replace`, so a crash never leaves a half-written file).
- `class StorageError(Exception)`.

## Project layout
```
recipebox/
  pyproject.toml            # name recipebox, requires-python >=3.10, script recipebox = recipebox.cli:main, pytest as dev extra
  README.md                 # written later by docs-writer
  docs/PLAN.md
  reports/                  # agent reports
  src/recipebox/
    __init__.py             # __version__ = "0.1.0"
    __main__.py             # from .cli import main; raise SystemExit(main())
    models.py
    units.py
    core.py
    storage.py
    cli.py                  # argparse; main(argv: list[str] | None = None) -> int
  tests/
    conftest.py             # fixture: tmp JSON path via monkeypatch of RECIPEBOX_FILE
    test_units.py
    test_core.py
    test_storage.py
    test_cli.py             # calls cli.main([...]) and checks capsys output + return code
```
(`web.py` and `static/` are added later by the frontend agent; not part of this plan.)

## Dependencies
- Runtime: none (standard library only).
- Dev: `pytest` - test runner used by the tester agent.

## Tasks
- [x] T1 Create `recipebox/` skeleton: `pyproject.toml` (src layout, setuptools, console script `recipebox = recipebox.cli:main`, optional `dev = ["pytest"]`), `src/recipebox/__init__.py`, `__main__.py`, empty `reports/`.
- [x] T2 Create venv `recipebox/.venv`, install with `pip install -e .[dev]` (use `.venv/Scripts/python.exe` or `.venv/bin/python.exe`, whichever exists).
- [x] T3 Implement `models.py` (`Ingredient`, `Recipe`, `to_dict`/`from_dict`).
- [x] T4 Implement `units.py` (aliases, families, `normalize_unit`, `unit_family`, `to_base`, `pretty`, `format_quantity`).
- [x] T5 Implement `core.py` parsing: `parse_quantity` (int, decimal, `a/b`, `a b/c`), `parse_ingredient`, `format_ingredient`.
- [x] T6 Implement `core.py` recipe ops: `find_recipe`, `add_recipe`, `delete_recipe`, `scale_recipe`.
- [x] T7 Implement `core.py` shopping: `parse_shop_spec`, `shopping_list` (group by name+family, convert to base, sum, pretty, sort).
- [x] T8 Implement `storage.py`: `resolve_path` (CLI > env `RECIPEBOX_FILE` > `./recipes.json`), `load_recipes`, atomic `save_recipes`, `StorageError`.
- [x] T9 Implement `cli.py`: global `--file`, subcommands `add`, `list`, `show`, `delete`, `scale`, `shop`; exact output strings from Features; errors to stderr with exit 1; `main()` returns int. Leave the parser easy to extend with a `web` subcommand (build subparsers in one function).
- [x] T10 Smoke test manually: run each acceptance example from F1-F6 against a temp file via `--file`; delete the temp file afterwards.
- [ ] T11 (tester) Write tests in `tests/` covering every acceptance criterion; run `pytest`.

## Out of scope
- Web page (added later by the frontend agent).
- Editing a recipe in place (delete and re-add instead), cooking steps/instructions beyond a free-text `notes` field.
- Density-based conversion between mass and volume, imperial mass units (oz, lb), fl oz, pinch/dash as units.
- Unicode fraction characters (e.g. `½`) and comma decimal separators.
- Categories, tags, search, ratings, images, nutrition.
- Import/export of other formats, multi-user or cloud sync, a database.
- Concurrent writes from several processes (last write wins).

## Web page
`recipebox [--file PATH] web [--port N] [--no-browser]` starts a local server at `http://127.0.0.1:8770/` (default port 8770) and opens the browser unless `--no-browser` is given. It uses the same data file as the CLI (same `--file` / `RECIPEBOX_FILE` / `./recipes.json` rules). Code: `src/recipebox/web.py`, page: `src/recipebox/static/` (`index.html`, `app.css`, `app.js`).

For tests, `recipebox.web.make_server(path, port=0)` returns `(server, app)` without starting it; run `server.serve_forever()` in a thread, read the port from `server.server_address[1]`, the token from `app.token`, and call `server.shutdown(); server.server_close()` at the end.

### API
Every recipe object has the shape `{"name", "servings", "ingredients": [{"name","quantity","unit"}], "notes", "lines": ["200 g flour", ...]}`. All errors return `{"error": "<message>"}` (never a traceback); user errors use status 400 with the same message text as the CLI (without the `Error: ` prefix).

| Method | Path | Body / query | Success (200) |
|---|---|---|---|
| GET | `/api/recipes` | - | `{"recipes": [recipe, ...]}` sorted by name, case-insensitive |
| GET | `/api/recipe` | `?name=NAME` | `{"recipe": recipe}` |
| GET | `/api/scale` | `?name=NAME&people=N` | `{"name", "from_servings", "to_servings", "recipe": scaled recipe}` |
| GET | `/api/shop` | `?spec=NAME[:N]&spec=...` (repeatable) | `{"recipe_count", "items": [{"name","quantity","unit"}], "lines": [...]}` |
| POST | `/api/add` | `{"name", "servings", "ingredients": ["200 g flour", ...], "notes"?}` | `{"recipe": stored recipe}` |
| POST | `/api/delete` | `{"name"}` | `{"deleted": "<stored name>"}` |

### Acceptance criteria
- W1. `GET /` returns 200 HTML containing `<meta name="token" content="...">` with the real token (not the `{{TOKEN}}` placeholder); `/app.css` and `/app.js` return 200; an unknown path returns 404 JSON.
- W2. `POST /api/add` with `{"name":"Pancakes","servings":2,"ingredients":["200 g flour","2 eggs","300 ml milk"]}` (and a valid `X-Token`) returns 200 and `{"recipe": {...}}` whose `ingredients` equal `[{"name":"flour","quantity":200,"unit":"g"},{"name":"eggs","quantity":2,"unit":""},{"name":"milk","quantity":300,"unit":"ml"}]`; the data file now contains it and `recipebox --file <same file> list` shows it. `servings` may also be the string `"2"`.
- W3. Adding `pancakes` again returns 400 `{"error": "recipe 'pancakes' already exists"}` and the file is unchanged.
- W4. `POST /api/add` with `servings` 0, `"x"`, or `true` -> 400; with `ingredients` `[]` or only blank strings -> 400 `at least one ingredient is required`; with `["abc flour"]` -> 400 `invalid quantity 'abc' in 'abc flour'`; with `["200 g"]` -> 400; missing/blank `name` -> 400.
- W5. `GET /api/recipes` with no file returns 200 `{"recipes": []}` and does not create the file. With Pancakes and Omelette stored it returns them in order Omelette, Pancakes.
- W6. `GET /api/recipe?name=PANCAKES` returns 200 with the recipe (case-insensitive); `?name=Unknown` returns 400 `{"error": "recipe 'Unknown' not found"}`.
- W7. `GET /api/scale?name=pancakes&people=3` returns 200 with `from_servings` 2, `to_servings` 3 and `recipe.lines` `["300 g flour","3 eggs","450 ml milk"]`; the stored recipe is unchanged. `people=0` or `people=x` -> 400; unknown name -> 400 not found.
- W8. With Pancakes and Omelette (F5), `GET /api/shop?spec=Pancakes&spec=Omelette` returns 200 with `recipe_count` 2 and `lines` `["15 ml butter","5 eggs","200 g flour","350 ml milk"]`; `spec=Pancakes:4&spec=Omelette` gives `["15 ml butter","7 eggs","400 g flour","650 ml milk"]`. `spec=Pancakes:0`, `spec=Pancakes:x`, an unknown recipe, or no `spec` at all -> 400.
- W9. `POST /api/delete` with `{"name":"pancakes"}` returns 200 `{"deleted":"Pancakes"}` and the recipe is gone from the file; deleting it again returns 400 `recipe 'pancakes' not found`.
- W10. A data file with invalid JSON makes every API call return 400 `could not read <path>: invalid JSON`, and POSTs leave the file unchanged.
- W11 (security). A POST without `X-Token` or with a wrong token -> 403 and nothing is saved. A POST with `Origin: http://evil.com` -> 403. Any request with `Host: evil.com` -> 403. A POST body over 20 KB -> 413. A body that is not valid JSON or not a JSON object -> 400. The server listens on 127.0.0.1 only.
- W12. `recipebox web --port 99999` prints an error and exits 1. The other CLI commands behave exactly as before.
