# RecipeBox

Save recipes in a local JSON file, scale them to any number of people, and build one combined shopping list from several recipes, from the command line or a local web page.

## Features

- Add, list, show and delete recipes (name, servings, ingredients, notes).
- Ingredients written as plain text: `"200 g flour"`, `"2 eggs"`, `"1 1/2 cups milk"`, `"0.5 l water"`.
- Scale a recipe to a different number of people (the stored recipe is not changed).
- Combined shopping list: the same ingredient is summed across recipes, with unit conversion inside a family (g/kg, ml/l/tsp/tbsp/cup).
- Local web page (`recipebox web`) with the same features, using the same data file.
- Standard library only, no runtime dependencies.

## Setup

Requires Python 3.10 or newer. Run these commands inside the `recipebox/` folder.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

On some Windows Python builds (including this project's machine) the venv puts its files in `.venv\bin` instead of `.venv\Scripts`. In that case use `.venv\bin\Activate.ps1`, or call the interpreter directly: `.venv/bin/python.exe -m pip install -e .`

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

To also install the test runner, use `pip install -e ".[dev]"`.

After installing, the `recipebox` command is available inside the venv. `python -m recipebox` works too.

## Where recipes are stored

The data file is chosen in this order:

1. `--file PATH`, placed **before** the command: `recipebox --file my.json list`
2. the environment variable `RECIPEBOX_FILE`
3. `recipes.json` in the current folder

A missing file counts as "no recipes yet". It is created (with parent folders) on the first save. If the file has invalid JSON or invalid values, commands print `Error: could not read <path>: ...`, exit with code 1, and never overwrite it.

```bash
# macOS / Linux
RECIPEBOX_FILE=~/recipes.json recipebox list
```

```powershell
# Windows PowerShell
$env:RECIPEBOX_FILE = "C:/Users/me/recipes.json"
recipebox list
```

## Usage

### Add a recipe

```
$ recipebox add Pancakes --servings 2 --ingredient "200 g flour" --ingredient "2 eggs" --ingredient "300 ml milk" --notes "Rest the batter 10 minutes."
Added recipe 'Pancakes' (2 servings, 3 ingredients).

$ recipebox add Omelette --servings 1 --ingredient "3 eggs" --ingredient "50 ml milk" --ingredient "1 tbsp butter"
Added recipe 'Omelette' (1 servings, 3 ingredients).
```

Ingredient format: `"QTY [UNIT] NAME"`.

- QTY: integer, decimal with `.` (`0.5`), fraction (`1/2`) or mixed number (`1 1/2`). Must be greater than 0.
- UNIT (optional): `g`, `kg`, `ml`, `l`, `tsp`, `tbsp`, `cup`, `pcs`, plus spelled-out forms such as `grams`, `liters`, `tablespoons`, `cups`, `pieces`. Any other word is treated as part of the name, so `"1 pinch salt"` is 1 x "pinch salt".
- NAME is required and is stored in lowercase.

Recipe names are unique and case-insensitive (`Pancakes` and `pancakes` are the same recipe):

```
$ recipebox add pancakes --servings 1 --ingredient "1 egg"
Error: recipe 'pancakes' already exists
```

There is no edit command: delete the recipe and add it again.

### List and show

```
$ recipebox list
Omelette (1 servings, 3 ingredients)
Pancakes (2 servings, 3 ingredients)

$ recipebox show pancakes
Pancakes (2 servings)
- 200 g flour
- 2 eggs
- 300 ml milk
Notes: Rest the batter 10 minutes.
```

### Scale

```
$ recipebox scale pancakes 3
Pancakes (scaled from 2 to 3 servings)
- 300 g flour
- 3 eggs
- 450 ml milk
```

Quantities are rounded to 2 decimals. Units are kept as stored when scaling.

### Shopping list

Each SPEC is `NAME` (use the recipe's own servings) or `NAME:PEOPLE` (scale it first). Listing a recipe twice counts it twice.

```
$ recipebox shop Pancakes Omelette
Shopping list (2 recipes)
- 15 ml butter
- 5 eggs
- 200 g flour
- 350 ml milk

$ recipebox shop Pancakes:4 Omelette
Shopping list (2 recipes)
- 15 ml butter
- 7 eggs
- 400 g flour
- 650 ml milk
```

Amounts are converted to g or ml, summed, and shown as kg or l from 1000 up (`800 g` + `0.5 kg` flour = `1.3 kg flour`). Mass and volume are never mixed: `200 g sugar` and `1 cup sugar` stay as two lines (`200 g sugar`, `240 ml sugar`).

### Delete

```
$ recipebox delete omelette
Deleted recipe 'Omelette'.
```

### Errors and exit codes

User errors print `Error: <message>` to stderr and exit with code 1, for example:

```
$ recipebox show Unknown
Error: recipe 'Unknown' not found
```

Argument errors from the parser (such as a missing argument) exit with code 2. `recipebox --version` prints `recipebox 0.1.0`.

## Web page

```
$ recipebox web
RecipeBox web page: http://127.0.0.1:8770/
Data file: C:/path/to/recipes.json
Press Ctrl+C to stop.
```

- Opens http://127.0.0.1:8770/ in your browser. Use `--no-browser` to skip that, and `--port N` to use another port (for example `recipebox web --port 8080`).
- Uses the same data file as the CLI, so `--file` goes before `web`: `recipebox --file my.json web`.
- Listens on 127.0.0.1 only. Stop it with Ctrl+C.
- A port outside 0-65535, or a port that is already in use, prints an `Error:` line and exits 1.

On the page you can:

- see all recipes and open one to view its ingredients and notes,
- add a recipe with the "New recipe" form (one ingredient per line, same text format as the CLI),
- delete a recipe,
- scale the open recipe with "Cook for" (- / + buttons, Reset),
- build a combined shopping list from several recipes (the same recipe can be added twice) and copy it.

## Running tests

```bash
pip install -e ".[dev]"
python -m pytest -q
```

On this machine: `.venv/bin/python.exe -m pytest -q` (362 tests). The web tests start temporary servers on random ports and shut them down again.

## Known limits

- No editing in place, no categories, search, or images. No oz, lb, fl oz, or pinch units, and no mass-to-volume conversion.
- Unicode fractions (`½`) and comma decimals (`0,5`) are not accepted.
- If several processes write the file at the same time, the last write wins.
- Very large quantities can overflow when scaled and show as `inf`.
- A hand-edited file with an unknown unit (for example `"oz"`) loads fine but fails only when used in `shop`.
- The web server has no read timeout, so a client that stops halfway through a request keeps one worker thread busy. This only matters on the local machine.
- POSTs without a `Content-Length` header (chunked) are read as an empty body.

## Project structure

```
recipebox/
  pyproject.toml
  README.md
  CHANGELOG.md
  docs/PLAN.md          # design and acceptance criteria
  reports/              # test and review reports
  src/recipebox/
    __main__.py         # python -m recipebox
    cli.py              # argparse commands
    core.py             # parsing, scaling, shopping list
    models.py           # Ingredient, Recipe dataclasses
    units.py            # units, conversion, number formatting
    storage.py          # JSON file load/save
    web.py              # local web server and JSON API
    static/             # index.html, app.css, app.js
  tests/                # pytest suite
```
