# Plan: ticketsort

## Goal

ticketsort is a small command line tool for a cinema or ticket desk. The user registers movies, each with a short movie code, and adds ticket codes. The tool sorts every ticket under the movie whose code its ticket code starts with, and shows the sorted groups. It is for one person running it on a Windows PC, with a web page added later by the frontend agent.

## Assumptions

1. **Interpretation of the idea.** Each movie has a *movie code* (e.g. `AVT`). Each ticket has a *ticket code* (e.g. `AVT-0001`). A ticket belongs to a movie when the ticket code starts with the movie code. Matching is case-insensitive (codes are stored uppercase).
2. **Overlapping movie codes.** If more than one movie code is a prefix of a ticket code (e.g. `AV` and `AVT` for `AVT-0001`), the **longest** matching movie code wins. Movie codes are unique, so there are no ties.
3. **Unmatched tickets** go into an `UNSORTED` group. They are not deleted.
4. **Movie code rules:** letters A-Z and digits 0-9 only, 1 to 10 characters, stored uppercase. A movie also has a title (free text, 1 to 100 characters, non-empty after trimming).
5. **Ticket code rules:** letters A-Z, digits 0-9 and hyphen `-` only, 1 to 30 characters, stored uppercase.
6. **Duplicate tickets** (same ticket code, case-insensitive) are rejected when added one at a time and skipped when imported. Duplicates are not counted twice.
7. **Storage:** one JSON file. Default path is `ticketsort-data.json` in the current working directory. It can be overridden by the global `--data PATH` option, then by the environment variable `TICKETSORT_DATA`. Precedence: `--data` > `TICKETSORT_DATA` > default. A missing file means an empty store. Writes are atomic (write to a temp file in the same folder, then `os.replace`).
8. **JSON layout:** `{"movies": {"AVT": "Avatar"}, "tickets": ["AVT-0001", "AVT-0002"]}`.
9. **Sorting order:** movie groups in alphabetical order of movie code. Tickets inside a group in ascending string order. `UNSORTED` is printed last.
10. **Errors:** user errors (bad code, duplicate, unknown movie, missing import file, corrupt JSON) print a one-line message to stderr and exit with code 1. Argument syntax errors use argparse's default exit code 2. Success is exit code 0.
11. **Core and CLI split.** All logic lives in `core.py` and `storage.py`. Functions take the store path as an argument and return plain dicts/lists/strings that can be converted to JSON. The CLI only parses arguments and prints. The web page (added later) will call the same core functions.
12. **Import file format:** plain text, one ticket code per line. Blank lines are ignored. Lines with invalid codes are reported with their line number on stderr and skipped. Import is UTF-8.
13. **Dependencies:** none. Standard library only (`argparse`, `json`, `pathlib`, `os`, `re`, `tempfile`).
14. **Python:** 3.10+. Venv at `ticketsort/.venv` (use `Scripts/python.exe` on Windows).
15. **Entry points:** `python -m ticketsort ...` and, after `pip install -e .`, the `ticketsort` command. The command is declared in `pyproject.toml`.
16. **No ticket removal command in v1.** To fix a wrong ticket, edit the JSON file by hand. This keeps the feature count small.

## Features

1. **Movie management.**
   - `movie add CODE TITLE` adds a movie. `movie list` lists movies. `movie remove CODE` removes a movie (its tickets are kept and become unsorted).
   - Acceptance criteria:
     1. `ticketsort movie add AVT "Avatar"` prints `Added movie AVT: Avatar` and exits 0.
     2. `ticketsort movie add avt "Other"` (same code, different case) prints an error containing `already exists` and exits 1.
     3. `ticketsort movie add "A V" X` prints an error about invalid movie code and exits 1.
     4. `ticketsort movie add ABCDEFGHIJK "X"` (11 characters) exits 1.
     5. `ticketsort movie add TIT "   "` (blank title) exits 1.
     6. `ticketsort movie list` with two movies prints one line per movie in the form `CODE  Title`, sorted by code.
     7. `ticketsort movie list` with no movies prints `No movies yet.` and exits 0.
     8. `ticketsort movie remove AVT` prints `Removed movie AVT` and exits 0. After that, `movie list` no longer shows `AVT`.
     9. `ticketsort movie remove ZZZ` (unknown) prints an error containing `not found` and exits 1.

2. **Ticket intake.**
   - `ticket add CODE` adds one ticket. `ticket import FILE` adds many tickets from a text file. `ticket list` lists all ticket codes, one per line, sorted.
   - Acceptance criteria:
     1. `ticketsort ticket add AVT-0001` prints `Added ticket AVT-0001` and exits 0.
     2. `ticketsort ticket add avt-0001` (same code, lowercase) prints an error containing `already exists` and exits 1.
     3. `ticketsort ticket add "AVT 0001"` (space) prints an error about invalid ticket code and exits 1.
     4. A file containing `AVT-0002`, an empty line, `AVT-0003`, `AVT-0002` and `bad code!` makes `ticket import FILE` print `Imported 2 tickets, skipped 1 duplicate, 1 invalid line.` and print `line 5: invalid ticket code` to stderr. Exit code is 0.
     5. `ticket import missing.txt` prints an error containing `file not found` and exits 1.
     6. `ticket list` with no tickets prints `No tickets yet.` and exits 0.

3. **Sorting tickets per movie.**
   - `sort` prints every movie with its matching tickets, then the `UNSORTED` group. The core function `sort_tickets(store_path)` returns the same data as a dict.
   - Acceptance criteria (store: movies `AVT`="Avatar", `TIT`="Titanic", `AV`="Av test"; tickets `AVT-0002`, `AVT-0001`, `TIT-0100`, `AV-0009`, `ZZZ-1`):
     1. `ticketsort sort` prints exactly:
        ```
        AV  Av test (1 ticket)
          AV-0009
        AVT  Avatar (2 tickets)
          AVT-0001
          AVT-0002
        TIT  Titanic (1 ticket)
          TIT-0100
        UNSORTED (1 ticket)
          ZZZ-1
        ```
        and exits 0. (`AV-0009` goes to `AV` because no longer movie code matches; `AVT-0001` goes to `AVT`, not `AV`, because `AVT` is the longest match.)
     2. A movie with no tickets is still printed with `(0 tickets)` and no ticket lines.
     3. With no movies at all, every ticket is printed under `UNSORTED`.
     4. With an empty store, `sort` prints `No tickets yet.` and exits 0.
     5. `sort_tickets(path)` returns a dict with keys `groups` (list of `{"code", "title", "tickets"}`) and `unsorted` (list of ticket codes). `json.dumps` of the result works without error.
     6. Matching is case-insensitive: ticket `avt-0005` (stored uppercase) is sorted under `AVT`.

4. **Persistence.**
   - All changes are saved to the JSON store file immediately. Data survives between separate runs.
   - Acceptance criteria:
     1. Run `movie add AVT "Avatar"` and then, in a new process, `movie list`. `AVT` is shown.
     2. The store file contains valid JSON with keys `movies` (object) and `tickets` (list).
     3. If the store file does not exist, any read command works as an empty store and does not create the file. Write commands create it.
     4. If the store file contains invalid JSON, every command prints an error containing `corrupt` (or `could not read`) and exits 1. The file is not modified.
     5. `--data other.json` uses that file. Without the flag, `TICKETSORT_DATA=other.json` is used. The flag wins over the variable when both are set.
     6. Saving writes to a temp file first and then replaces the store file (`os.replace`). A failed write leaves the old file intact.

5. **Command line interface.**
   - One entry point `ticketsort` (also `python -m ticketsort`) with subcommands `movie`, `ticket`, `sort`. The subparser layout must make adding a `web` subcommand easy later (no web code yet).
   - Acceptance criteria:
     1. `python -m ticketsort --help` prints usage listing `movie`, `ticket` and `sort`, and exits 0.
     2. `python -m ticketsort movie` (no action) prints usage for `movie` and exits 2.
     3. An unknown command (`ticketsort foo`) exits 2.
     4. Every user error exits 1 with the message on stderr. No Python traceback is shown for user errors.
     5. Running `ticketsort` with no arguments prints the top-level help and exits 2.
     6. `main(argv)` in `cli.py` returns the exit code as an int, so tests can call it without starting a new process.

6. **Core API for the web page.**
   - `core.py` exposes these functions, all taking `store_path` first: `list_movies`, `add_movie`, `remove_movie`, `list_tickets`, `add_ticket`, `import_tickets`, `sort_tickets`. Each returns JSON-serializable data. Each raises `TicketSortError` (subclass of `ValueError`) for user errors.
   - Acceptance criteria:
     1. `from ticketsort.core import add_movie, sort_tickets, TicketSortError` works from the venv.
     2. `add_movie(path, "avt", "Avatar")` returns `{"code": "AVT", "title": "Avatar"}`.
     3. `add_movie(path, "AVT", "Again")` raises `TicketSortError`.
     4. `import_tickets(path, file_path)` returns `{"imported": int, "skipped_duplicates": int, "invalid_lines": [int, ...]}`.
     5. No function prints to stdout or reads `sys.argv`.

## Project layout

```
ticketsort/
  pyproject.toml              # name, version 0.1.0, requires-python >=3.10, no deps, script entry point
  .gitignore                  # .venv/, ticketsort-data.json, __pycache__/, *.egg-info/
  docs/PLAN.md                # this file
  reports/run-log.md          # boss run log (exists)
  src/ticketsort/
    __init__.py               # __version__ = "0.1.0"
    __main__.py               # calls cli.main and exits with its code
    core.py                   # TicketSortError, validation, matching, movie/ticket/sort functions
    storage.py                # store path resolution, load_store, save_store (atomic)
    cli.py                    # argparse setup, main(argv) -> int
  tests/                      # created by tester only
  .venv/                      # created by coder (not committed)
```

Coder creates everything above except `tests/` and `reports/`. The frontend agent later adds `src/ticketsort/web.py` and `src/ticketsort/static/`, and adds the `web` subcommand to `cli.py`.

## Dependencies

None. The app uses only the Python 3.10+ standard library, because the whole feature set is file and text handling.

## Tasks

- [ ] T1 Create `ticketsort/pyproject.toml` (name `ticketsort`, version `0.1.0`, `requires-python = ">=3.10"`, no dependencies, script `ticketsort = "ticketsort.cli:main"` adapted so the exit code is passed on), `src/ticketsort/__init__.py`, `src/ticketsort/__main__.py`, and `.gitignore`. Create the venv with `python -m venv .venv` inside `ticketsort/`, then run `pip install -e .` in it. Check which of `.venv/Scripts/python.exe` or `.venv/bin/python.exe` exists and use it.
- [ ] T2 Write `src/ticketsort/core.py` with `TicketSortError(ValueError)`, the regexes `^[A-Z0-9]{1,10}$` (movie code) and `^[A-Z0-9-]{1,30}$` (ticket code), normalisation to uppercase after `strip()`, and title validation (1 to 100 characters after `strip()`).
- [ ] T3 Write `src/ticketsort/storage.py`: `resolve_store_path(flag_value)` (flag > `TICKETSORT_DATA` > `ticketsort-data.json`), `load_store(path)` (missing file gives empty store `{"movies": {}, "tickets": []}`, bad JSON or wrong shape raises `TicketSortError` with `corrupt` in the message), and `save_store(path, data)` (temp file in same folder, then `os.replace`). Use UTF-8 and `pathlib.Path`.
- [ ] T4 Implement the core operations in `core.py`: `list_movies`, `add_movie`, `remove_movie`, `list_tickets`, `add_ticket`, `import_tickets`, and `sort_tickets` (longest-prefix matching, grouping, ordering rules from Assumptions 2, 3, 9). Each takes `store_path` first and uses storage functions. Return values as described in Feature 6.
- [ ] T5 Write `src/ticketsort/cli.py`: argparse with global `--data`, subcommands `movie add|list|remove`, `ticket add|import|list`, `sort`. `main(argv=None) -> int` prints results to stdout, errors to stderr, and returns 0 or 1 (2 for argparse). Print the exact `sort` layout from Feature 3. Keep the parser built in a function (e.g. `build_parser()`) so a `web` subcommand can be added later without restructuring.
- [ ] T6 Smoke test by hand: run every command from the acceptance criteria in a scratch store file under `ticketsort/` (delete the scratch file afterwards) and check the outputs and exit codes. Confirm `python -m ticketsort --help` works. Do not write files in `tests/`. Do not start any server or background process.
- [ ] T7 Final check: `src/ticketsort/` contains no web code, no third-party imports, and no print calls in `core.py` or `storage.py`. Report to the caller the list of public functions in `core.py` and `cli.py` and any deviations from this plan.

## Out of scope

- The web page and the `web` command (frontend agent, later).
- Ticket removal, editing tickets or movies, and editing the JSON file through the CLI.
- Showtimes, seats, prices, customers, payments, and ticket sales.
- Generating ticket codes or printing tickets.
- Databases (SQLite or other), network access, user accounts, or authentication.
- Importing from CSV, Excel, PDF, or any format other than one code per line.
- Sorting by anything other than movie code (date, price, seat).
- Non-ASCII movie or ticket codes.
