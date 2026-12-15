# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-15

### Added
- `recipebox` command line with `add`, `list`, `show`, `delete`, `scale`, `shop` and `web` commands (also `python -m recipebox`).
- Ingredient parsing from text (`"200 g flour"`, `"1 1/2 cups milk"`) with integers, decimals, fractions and mixed numbers.
- Units g, kg, ml, l, tsp, tbsp, cup and pcs, with spelled-out aliases.
- Recipe scaling to any number of people without changing the stored recipe.
- Combined shopping list across recipes (`NAME` or `NAME:PEOPLE`), summing within mass and volume families and showing kg/l from 1000 up.
- JSON storage chosen by `--file`, then `RECIPEBOX_FILE`, then `./recipes.json`, with atomic saves and clear errors for invalid files.
- Local web page (`recipebox web`, default http://127.0.0.1:8770/, `--port`, `--no-browser`) with a JSON API, token, Host and Origin checks, and a 20 KB body limit.
- pytest suite covering the CLI, core logic, storage and web API.
