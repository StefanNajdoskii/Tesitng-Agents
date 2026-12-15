# ticketsort

ticketsort sorts cinema ticket codes into groups, one group per movie. You register each movie with a short movie code (for example `AVT`), add ticket codes (for example `AVT-0001`), and ticketsort puts every ticket under the movie whose code its ticket code starts with.

## Features

- Add, list and remove movies (`movie add`, `movie list`, `movie remove`).
- Add tickets one at a time or import many from a text file (`ticket add`, `ticket import`, `ticket list`).
- Sort all tickets into movie groups, with tickets that match no movie in an `UNSORTED` group (`sort`).
- Web page on your own PC (`ticketsort web`) with the same features.
- Data is kept in one JSON file that you can back up or open in a text editor.
- Standard library only. No dependencies.

## Requirements

- Python 3.10 or newer.
- Windows, macOS or Linux.

## Setup

Run these commands in the `ticketsort` folder.

### Windows (PowerShell or cmd)

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
```

To run the `ticketsort` command from the venv without typing the full path, activate it first:

```powershell
.venv\Scripts\activate
```

### macOS / Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

To use the `ticketsort` command, activate the venv first:

```bash
source .venv/bin/activate
```

The examples below use `ticketsort`. If you do not activate the venv, replace `ticketsort` with `.venv\Scripts\ticketsort.exe` on Windows or `.venv/bin/ticketsort` on macOS/Linux, or run `python -m ticketsort` with the venv's Python.

## Usage

### Movies

```text
ticketsort movie add AVT "Avatar"
Added movie AVT: Avatar

ticketsort movie add TIT "Titanic"
Added movie TIT: Titanic

ticketsort movie list
AVT  Avatar
TIT  Titanic

ticketsort movie remove TIT
Removed movie TIT
```

`movie remove` deletes the movie. Its tickets are kept and become `UNSORTED`.

### Tickets

```text
ticketsort ticket add AVT-0001
Added ticket AVT-0001

ticketsort ticket list
AVT-0001
AVT-0002
AVT-0003
```

Import a text file with one ticket code per line. Blank lines are ignored, duplicates are skipped and invalid lines are reported with their line number. For example, `tickets.txt` contains:

```text
AVT-0002

AVT-0003
AVT-0002
bad code!
```

```text
ticketsort ticket import tickets.txt
line 5: invalid ticket code
Imported 2 tickets, skipped 1 duplicate, 1 invalid line.
```

The line `line 5: invalid ticket code` goes to stderr. The import file must be UTF-8.

### Sorting

```text
ticketsort sort
AV  Av test (1 ticket)
  AV-0009
AVT  Avatar (3 tickets)
  AVT-0001
  AVT-0002
  AVT-0003
TIT  Titanic (1 ticket)
  TIT-0100
UNSORTED (1 ticket)
  ZZZ-1
```

When two movie codes both match a ticket, the longer code wins. `AVT-0001` goes to `AVT`, not `AV`. Matching is case-insensitive.

### Choosing the store file

All data is saved to one JSON file. The file is chosen in this order:

1. The `--data PATH` option, for example `ticketsort --data my-cinema.json sort`.
2. The `TICKETSORT_DATA` environment variable.
3. `ticketsort-data.json` in the current folder.

```powershell
$env:TICKETSORT_DATA = "C:\Cinema\data.json"   # Windows PowerShell
```

```bash
export TICKETSORT_DATA=~/cinema/data.json       # macOS / Linux
```

A missing file is treated as empty. Read commands do not create it. Write commands create it.

### Errors and exit codes

| Exit code | Meaning |
|---|---|
| 0 | Success |
| 1 | User error (bad code, duplicate, unknown movie, missing import file, corrupt store). The message is printed to stderr. |
| 2 | Wrong command or arguments. Argparse prints the usage. |

## Web page

Start the web page with:

```text
ticketsort web
ticketsort web page running at http://127.0.0.1:8771/
Press Ctrl+C to stop.
```

Your browser opens at that address. Options:

- `--port PORT` uses another port (1 to 65535). Default is 8771.
- `--no-browser` does not open the browser. Open the URL yourself.

Example:

```text
ticketsort web --port 9000 --no-browser
```

Stop the server with Ctrl+C in the terminal.

On the page you can:

- Add a movie with its code and title.
- Add a single ticket code.
- Import tickets by choosing a text file or pasting codes, one per line.
- See the list of movies.
- See all tickets sorted into movie groups, with `UNSORTED` at the end.

The web page is local only. It listens on `127.0.0.1` and accepts requests only from `127.0.0.1` or `localhost`, so other computers on your network cannot reach it. It uses the same store file as the command line, so changes made in one show up in the other.

## Code rules

| Item | Rule |
|---|---|
| Movie code | 1 to 10 letters or digits (A-Z, 0-9). No spaces or other symbols. Stored in uppercase. |
| Movie title | 1 to 100 characters after trimming spaces. Cannot be blank. |
| Ticket code | 1 to 30 letters, digits or hyphens (A-Z, 0-9, `-`). Stored in uppercase. |
| Matching | A ticket belongs to the movie whose code it starts with. If several movie codes match, the longest one wins. |
| Case | Codes are case-insensitive. `avt-0001` is stored as `AVT-0001`. |
| Duplicates | A ticket code can only be stored once. Adding a duplicate is an error. Importing skips it. |

## Data file

The store file is plain JSON:

```json
{
  "movies": {"AVT": "Avatar", "TIT": "Titanic"},
  "tickets": ["AVT-0001", "AVT-0002", "TIT-0100"]
}
```

The file holds all your movies and tickets. Back it up by copying it. Changes are saved right away. Writes go to a temporary file first, then replace the store, so a failed write does not damage the old file. There is no command to remove a single ticket in this version. To fix a wrong ticket, edit the JSON file by hand (keep it valid JSON).

If the file is not valid JSON, every command prints an error and exits 1. The file is not changed.

## Running tests

With the venv set up, install pytest if it is not installed, then run the tests from the `ticketsort` folder:

```powershell
.venv\Scripts\python.exe -m pip install pytest
.venv\Scripts\python.exe -m pytest
```

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest
```

## Project structure

```text
ticketsort/
  pyproject.toml          package metadata and the ticketsort command
  README.md
  CHANGELOG.md
  docs/PLAN.md            plan and acceptance criteria
  reports/                agent reports
  src/ticketsort/
    __init__.py           version
    __main__.py           python -m ticketsort
    cli.py                argument parsing and printing
    core.py               validation, movie and ticket operations, sorting
    storage.py            store path, load and atomic save
    errors.py             TicketSortError
    web.py                local web server and API
    static/               web page (HTML, CSS, JavaScript)
  tests/                  test suite
```
