# Plan: cinemabook

## Goal

cinemabook is a small seat booking tool for one person working at a cinema desk. The user adds movies and screenings (date, time, hall size in rows and seats per row, ticket prices), books seats for a customer with adult, child or student tickets, cancels bookings, and sees a sales report for each screening. Everything is stored in a local SQLite database. The command line prints a text seat map. A web page with a clickable seat map is added later by the frontend agent, and it calls the same core functions.

## Assumptions

1. **Storage.** One SQLite file, using the standard library `sqlite3`. The default path is `cinemabook.db` in the current working directory. It can be overridden by the global `--db PATH` option, then by the environment variable `CINEMABOOK_DB`. Precedence: `--db` > `CINEMABOOK_DB` > default. The schema is created on first use (`CREATE TABLE IF NOT EXISTS`). Every connection runs `PRAGMA foreign_keys = ON`.
2. **Schema** (exact):
   ```sql
   CREATE TABLE IF NOT EXISTS movies (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       title TEXT NOT NULL UNIQUE COLLATE NOCASE
   );
   CREATE TABLE IF NOT EXISTS screenings (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       movie_id INTEGER NOT NULL REFERENCES movies(id),
       date TEXT NOT NULL,            -- 'YYYY-MM-DD'
       time TEXT NOT NULL,            -- 'HH:MM' 24h
       rows INTEGER NOT NULL CHECK (rows BETWEEN 1 AND 26),
       seats_per_row INTEGER NOT NULL CHECK (seats_per_row BETWEEN 1 AND 50),
       price_adult INTEGER NOT NULL CHECK (price_adult >= 0),
       price_child INTEGER NOT NULL CHECK (price_child >= 0),
       price_student INTEGER NOT NULL CHECK (price_student >= 0)
   );
   CREATE TABLE IF NOT EXISTS bookings (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       screening_id INTEGER NOT NULL REFERENCES screenings(id),
       customer_name TEXT NOT NULL,
       created_at TEXT NOT NULL       -- ISO timestamp, local time, seconds precision
   );
   CREATE TABLE IF NOT EXISTS booking_seats (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
       screening_id INTEGER NOT NULL REFERENCES screenings(id),
       row_label TEXT NOT NULL,
       seat_number INTEGER NOT NULL,
       ticket_type TEXT NOT NULL CHECK (ticket_type IN ('adult','child','student')),
       price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
       UNIQUE (screening_id, row_label, seat_number)
   );
   ```
3. **No double booking, enforced twice.** (a) In code: before inserting, `book_seats` checks every requested seat against the seats already booked and raises `SeatTakenError`. (b) In the database: the `UNIQUE (screening_id, row_label, seat_number)` constraint blocks duplicates. Any `sqlite3.IntegrityError` from it is caught and raised again as `SeatTakenError`. A booking is all-or-nothing: it runs in one transaction, and if any seat fails, nothing is saved.
4. **Money** is stored and computed as integer cents everywhere. Input prices are decimal strings like `10`, `10.5`, `10.50`. They are parsed without floats (max 2 decimals, range 0 to 9999.99). Output format is `12.50` (two decimals, no currency symbol). The currency is assumed to be EUR but is not printed.
5. **Default prices per screening:** adult `10.00` (1000), child `6.00` (600), student `8.00` (800). They can be overridden per screening when it is created. Screening prices cannot be edited later (v1).
6. **Price snapshot.** Each booked seat stores the price it was sold at (`price_cents`). Reports add up these stored prices.
7. **Seat naming.** Rows are letters `A`..`Z` (row 1 = `A`). Seats are numbered from 1. A seat is written `A5`. Seat input is case-insensitive (`a5` = `A5`). Max hall size is 26 rows x 50 seats.
8. **Ticket types:** `adult`, `child`, `student` (input is case-insensitive, stored lowercase). In CLI seat specs the type follows a colon: `A5:child`. Without a type, the seat is `adult`.
9. **Movies** have only a title (1 to 100 characters after trimming, unique case-insensitive). No duration, genre or rating.
10. **Screenings** have a movie, a date (`YYYY-MM-DD`, must be a real calendar date), a time (`HH:MM`, 00:00 to 23:59), rows and seats per row. Past dates are allowed. There is no hall name and no check for overlapping screenings.
11. **Customer name:** 1 to 100 characters after trimming. Not unique. There is no customer table.
12. **Cancelling** deletes the booking and all its seats (cascade), so the seats become free and their money no longer counts. Cancelling single seats from a booking is not supported.
13. **Errors.** Core raises `CinemaError` (subclass of `ValueError`) or one of its subclasses `ValidationError`, `NotFoundError`, `SeatTakenError`. The CLI prints `Error: <message>` to stderr and exits 1. Argparse syntax errors exit 2. Success exits 0.
14. **Core / CLI split.** All logic is in `db.py`, `money.py` and `core.py`. Core functions take `db_path` as the first argument and return plain dicts/lists of `str`/`int`/`bool` (JSON-ready). The CLI only parses arguments, calls core, and prints. The later web page calls the same functions.
15. **Sorting.** Movies by id. Screenings by date, time, id. Bookings by id. Seats inside a booking by row, then seat number.
16. **Entry points:** `python -m cinemabook ...` and, after `pip install -e .`, the `cinemabook` command (`[project.scripts] cinemabook = "cinemabook.cli:main"`).
17. **Dependencies:** none at runtime. Standard library only. `pytest` is used for tests (dev only).
18. **Python 3.10+**, venv at `cinemabook/.venv` (check whether `Scripts/python.exe` or `bin/python.exe` exists).

## Features

1. **Movies.**
   - `movie add TITLE`, `movie list`.
   - Acceptance criteria:
     1. On an empty db, `cinemabook movie add "Dune"` prints `Added movie 1: Dune` and exits 0.
     2. Then `cinemabook movie add "dune"` prints an error containing `already exists` and exits 1.
     3. `cinemabook movie add "   "` prints an error containing `title` and exits 1. A 101-character title exits 1.
     4. With movies Dune (1) and Alien (2), `movie list` prints exactly `1  Dune` and `2  Alien` (two spaces), one per line.
     5. `movie list` on an empty db prints `No movies yet.` and exits 0.
     6. Core: `add_movie(db, "Dune")` returns `{"id": 1, "title": "Dune"}`. `list_movies(db)` returns a list of such dicts.

2. **Screenings.**
   - `screening add MOVIE_ID DATE TIME --rows N --seats M [--adult P] [--child P] [--student P]`, `screening list [--movie ID]`.
   - Acceptance criteria:
     1. `cinemabook screening add 1 2026-12-20 19:30 --rows 5 --seats 8` prints `Added screening 1: Dune on 2026-12-20 at 19:30 (5 rows x 8 seats)` and exits 0. Its prices are 1000/600/800 cents.
     2. With `--adult 12.50 --child 7 --student 9.5`, the stored prices are 1250, 700, 950.
     3. Movie id 99 (unknown) prints an error containing `not found` and exits 1.
     4. Date `2026-02-30`, date `20-12-2026`, time `25:00` and time `7pm` each exit 1 with an error.
     5. `--rows 0`, `--rows 27`, `--seats 0` and `--seats 51` each exit 1.
     6. Prices `-1`, `abc`, `10.505` and `10000` each exit 1.
     7. `screening list` prints one line per screening in the form `ID  DATE TIME  TITLE  ROWSxSEATS  free F/C`, for example `1  2026-12-20 19:30  Dune  5x8  free 40/40`, sorted by date, time, id. `--movie 1` shows only screenings of movie 1.
     8. `screening list` with no screenings prints `No screenings yet.` and exits 0.
     9. Core: `add_screening(db, movie_id, date, time, rows, seats_per_row, price_adult=1000, price_child=600, price_student=800)` returns a dict with keys `id, movie_id, title, date, time, rows, seats_per_row, price_adult, price_child, price_student`. `list_screenings(db, movie_id=None)` returns a list of such dicts with two more int keys, `capacity` and `free`. `get_screening(db, id)` returns one dict (same keys as `add_screening`) or raises `NotFoundError`.

3. **Seat map.**
   - `seats SCREENING_ID` prints a text seat map. Core `seat_map(db, id)` returns the data. `render_seat_map(data)` returns the text.
   - Acceptance criteria:
     1. For screening 1 (Dune, 2026-12-20 19:30, 3 rows x 4 seats) with A2 and C4 booked, `cinemabook seats 1` prints exactly these lines (shown between the markers; the first character of each line is at the start of the line):
        ```
        Screening 1: Dune on 2026-12-20 at 19:30
            SCREEN
            1  2  3  4
        A   .  X  .  .
        B   .  .  .  .
        C   .  .  .  X
        Legend: . free, X booked
        ```
        Formatting rule: the header line is two spaces followed by each seat number right-aligned in width 3 (`"  " + "".join(f"{n:>3}" ...)`). Each row line is the row letter, one space, then each symbol (`.` or `X`) right-aligned in width 3. The `SCREEN` line is `"SCREEN".center(len(header_line)).rstrip()`. No line has trailing spaces.
     2. `seats 99` prints an error containing `not found` and exits 1.
     3. Core: `seat_map(db, 1)` returns `{"screening": {...same as get_screening...}, "rows": [{"label": "A", "seats": [{"seat": "A1", "number": 1, "booked": False}, ...]}, ...], "capacity": 12, "free": 10}`.

4. **Booking seats.**
   - `book SCREENING_ID --name NAME SEAT [SEAT ...]` where SEAT is `A5` or `A5:child` / `A5:student` / `A5:adult`. `bookings SCREENING_ID` lists bookings.
   - Acceptance criteria (screening 1: 5x8, default prices):
     1. `cinemabook book 1 --name "Ana Petrova" A1 a2:child A3:student` prints exactly:
        ```
        Booking 1 for Ana Petrova
          A1 adult 10.00
          A2 child 6.00
          A3 student 8.00
        Total: 24.00
        ```
        and exits 0.
     2. Then `cinemabook book 1 --name Bob A3 A4` prints an error containing `A3 is already booked`, exits 1, and A4 stays free (all-or-nothing).
     3. `book 1 --name Bob B1 B1` exits 1 with an error containing `listed twice`.
     4. `book 1 --name Bob F1` (row F does not exist in a 5-row hall) and `book 1 --name Bob A9` each exit 1 with an error containing `does not exist`.
     5. `book 1 --name Bob B1:senior` exits 1 with an error containing `ticket type`. `book 1 --name Bob 1A` exits 1 (invalid seat).
     6. `book 1 --name "  " B1` exits 1 with an error containing `name`.
     7. `book 99 --name Bob A1` exits 1 with an error containing `not found`.
     8. Database level: inserting a second row into `booking_seats` with the same `screening_id`, `row_label` and `seat_number` directly through `sqlite3` raises `sqlite3.IntegrityError`.
     9. The same seat (e.g. A1) can be booked in two different screenings.
     10. `bookings 1` prints one line per booking in the form `ID  NAME  SEATS  TOTAL`, for example `1  Ana Petrova  A1 A2 A3  24.00`. With no bookings it prints `No bookings yet.`
     11. Core: `book_seats(db, screening_id, customer_name, seats)`, where `seats` is a list of `{"seat": "A1", "type": "adult"}` dicts (`type` optional, default adult), returns `{"id", "screening_id", "customer_name", "created_at", "seats": [{"seat", "type", "price_cents"}], "total_cents"}`. `list_bookings(db, screening_id)` returns a list of these dicts. Helper `parse_seat_spec("a2:child")` returns `{"seat": "A2", "type": "child"}`.

5. **Cancel booking.**
   - `cancel BOOKING_ID`.
   - Acceptance criteria:
     1. After 4.1, `cinemabook cancel 1` prints `Cancelled booking 1 (3 seats freed)` and exits 0.
     2. After that, `book 1 --name Bob A1` succeeds, and `bookings 1` no longer lists booking 1.
     3. `cancel 1` again (or `cancel 99`) prints an error containing `not found` and exits 1.
     4. Core: `cancel_booking(db, booking_id)` returns `{"id": 1, "screening_id": 1, "seats_freed": 3, "refund_cents": 2400}`.

6. **Screening report.**
   - `report SCREENING_ID`.
   - Acceptance criteria:
     1. Screening 1 (5x8) with only booking 4.1: `cinemabook report 1` prints exactly:
        ```
        Screening 1: Dune on 2026-12-20 at 19:30
        Capacity: 40
        Sold: 3 (adult 1, child 1, student 1)
        Free: 37
        Revenue: 24.00
        ```
     2. With no bookings it shows `Sold: 0 (adult 0, child 0, student 0)`, `Free: 40` and `Revenue: 0.00`.
     3. After a booking is cancelled, its seats and money no longer appear in the report.
     4. `report 99` exits 1 with an error containing `not found`.
     5. Core: `screening_report(db, id)` returns `{"screening": {...}, "capacity": 40, "sold": 3, "free": 37, "sold_by_type": {"adult": 1, "child": 1, "student": 1}, "revenue_cents": 2400, "bookings": 1}`.

Cross-cutting acceptance criteria:
- `money.parse_money("10")` == 1000, `parse_money("9.5")` == 950, `parse_money("0")` == 0. `parse_money("1.234")`, `parse_money("-1")`, `parse_money("abc")` and `parse_money("10000")` raise `ValidationError`. `money.format_money(2400)` == `"24.00"`, `format_money(5)` == `"0.05"`.
- `--db PATH` and `CINEMABOOK_DB` both select the database file. `--db` wins over the env var.
- `python -m cinemabook --help` exits 0.

## Project layout

```
cinemabook/
  pyproject.toml            # name cinemabook, requires-python >=3.10, script entry, dev extra with pytest
  .gitignore                # .venv/, __pycache__/, *.db, .pytest_cache/
  docs/PLAN.md
  reports/                  # agent reports
  src/cinemabook/
    __init__.py             # __version__ = "0.1.0"
    __main__.py             # calls cli.main()
    errors.py               # CinemaError, ValidationError, NotFoundError, SeatTakenError
    db.py                   # resolve_db_path(cli_value), connect(db_path) -> sqlite3.Connection (foreign_keys ON, row_factory Row, schema ensured)
    money.py                # parse_money(str) -> int, format_money(int) -> str
    core.py                 # all business functions listed in Features, validation, render_seat_map
    cli.py                  # argparse subcommands: movie add/list, screening add/list, seats, book, bookings, cancel, report; main(argv=None) -> int
    (web.py, static/)       # added later by the frontend agent, not by the coder
  tests/
    conftest.py             # tmp_path db fixture
    test_money.py
    test_db.py              # schema, unique constraint, foreign keys, cascade
    test_movies.py
    test_screenings.py
    test_seatmap.py
    test_booking.py
    test_cancel.py
    test_report.py
    test_cli.py             # runs cli.main([...]) with capsys, checks output and exit codes
```

## Dependencies

- None at runtime (standard library: `sqlite3`, `argparse`, `pathlib`, `datetime`, `re`, `os`).
- `pytest` (dev/test only, in `[project.optional-dependencies] dev`): test runner.

## Tasks

- [x] T1 Create the `cinemabook/` folder, `pyproject.toml` (src layout, script entry `cinemabook = "cinemabook.cli:main"`, dev extra `pytest`), `.gitignore`, `reports/`, the venv at `cinemabook/.venv`, then `pip install -e .[dev]`.
- [x] T2 `errors.py` with the four exception classes.
- [x] T3 `money.py`: `parse_money` (regex `^\d{1,4}(\.\d{1,2})?$`, no floats) and `format_money`.
- [x] T4 `db.py`: `resolve_db_path` and `connect`, which creates the schema exactly as in Assumption 2 and enables foreign keys.
- [x] T5 `core.py` movies: `add_movie` and `list_movies`, with title validation and duplicate detection (catch IntegrityError, raise `ValidationError` with "already exists").
- [x] T6 `core.py` screenings: date/time/size validation, `add_screening`, `get_screening`, `list_screenings` (with `capacity` and `free`).
- [x] T7 `core.py` seats: `parse_seat_spec`, seat range validation, `seat_map`, `render_seat_map` (exact format from Feature 3).
- [x] T8 `core.py` booking: `book_seats` in one transaction with the code-level check, the duplicate-in-request check, and IntegrityError turned into `SeatTakenError`; `list_bookings`.
- [x] T9 `core.py` `cancel_booking` (delete with cascade, return seats freed and refund).
- [x] T10 `core.py` `screening_report`.
- [x] T11 `cli.py`: global `--db`, all subcommands, the exact output strings from Features, `Error: ...` to stderr with exit 1; `__main__.py`.
- [x] T12 Smoke-run every acceptance example with `python -m cinemabook` against a temporary db, then delete the temporary db.

## Out of scope

- The web page and clickable seat map (added later by the frontend agent as `cinemabook web`).
- Editing or deleting movies and screenings; editing screening prices after creation.
- Cancelling single seats from a booking; changing or moving bookings.
- Hall names, multiple cinemas, overlapping-screening checks, movie durations.
- Customer accounts, login, payments, discounts other than the three ticket types, currency conversion, taxes.
- Printing or emailing tickets, QR codes.
- Concurrency beyond what SQLite transactions and the unique constraint provide.

## Web page

`cinemabook [--db PATH] web [--port N] [--no-browser]` starts a local server (`src/cinemabook/web.py`, standard library `ThreadingHTTPServer`) on `http://127.0.0.1:8772/` by default and opens the browser unless `--no-browser` is given. It uses the same database file as the CLI (`--db` > `CINEMABOOK_DB` > `./cinemabook.db`). Every API function calls `core` (and `money.parse_money` for prices); there is no separate business logic. POST handlers run under a `threading.Lock`. The page (`static/index.html`, `app.css`, `app.js`) is plain HTML/CSS/JS, offline, and works down to 400px wide. `pyproject.toml` ships `static/*` as package data.

API (JSON in and out):

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/api/movies` | | `{"movies": [{"id","title"}]}` |
| GET | `/api/screenings` | `?movie=ID` optional | `{"screenings": [... with "capacity","free"]}` |
| GET | `/api/seats` | `?screening=ID` | `core.seat_map` dict |
| GET | `/api/bookings` | `?screening=ID` | `{"bookings": [...]}` |
| GET | `/api/report` | `?screening=ID` | `core.screening_report` dict |
| POST | `/api/movie/add` | `{"title"}` | `{"id","title"}` |
| POST | `/api/screening/add` | `{"movie_id","date","time","rows","seats_per_row","adult"?,"child"?,"student"?}` (ids/sizes are JSON ints, prices are text like `"12.50"`; missing or empty price = default) | screening dict |
| POST | `/api/book` | `{"screening_id","customer_name","seats":[{"seat":"A1","type":"child"}]}` | booking dict |
| POST | `/api/cancel` | `{"booking_id"}` | `{"id","screening_id","seats_freed","refund_cents"}` |

Security: binds to 127.0.0.1 only; `Host` must be `127.0.0.1` or `localhost` (any port); every POST needs header `X-Token` equal to the random token (`secrets.token_urlsafe`) embedded in `/` as `<meta name="api-token" content="...">`; a POST with an `Origin` header whose host is not `127.0.0.1`/`localhost` is rejected; request bodies are capped at 20 KB. User data is placed in the page with `textContent` only.

Acceptance criteria (fresh temporary db, server started with `--no-browser --port <free port>`):
1. `GET /` returns 200, `text/html`, and contains `name="api-token"` with a token that is not `__TOKEN__`. `GET /app.css` and `GET /app.js` return 200.
2. `POST /api/movie/add` with `{"title": "Dune"}` and the token returns 200 and `{"id": 1, "title": "Dune"}`. Repeating it with `{"title": "dune"}` returns 400 with an `error` containing `already exists`. `{"title": "  "}` returns 400.
3. `GET /api/movies` returns 200 and `{"movies": [{"id": 1, "title": "Dune"}]}`.
4. `POST /api/screening/add` with `{"movie_id": 1, "date": "2026-12-20", "time": "19:30", "rows": 5, "seats_per_row": 8}` returns 200 with `price_adult` 1000, `price_child` 600, `price_student` 800. With `"adult": "12.50", "child": "7", "student": "9.5"` the prices are 1250, 700, 950.
5. `POST /api/screening/add` returns 400 with an `error` for: `movie_id` 99 (`not found`), date `2026-02-30`, time `25:00`, `rows` 27, `seats_per_row` 0, `adult` `"abc"`, `adult` `"10.505"`, and `rows` sent as text `"5"`.
6. `GET /api/screenings` returns the screening with `capacity` 40 and `free` 40; `GET /api/screenings?movie=1` returns it; `?movie=99` returns 400 (`not found`); `?movie=abc` returns 400.
7. `GET /api/seats?screening=1` returns `rows` with 5 entries of 8 seats each, all `booked: false`, `capacity` 40, `free` 40.
8. `POST /api/book` with `{"screening_id": 1, "customer_name": "Ana Petrova", "seats": [{"seat": "A1"}, {"seat": "a2", "type": "child"}, {"seat": "A3", "type": "student"}]}` returns 200 with `id` 1, seats `A1 adult 1000`, `A2 child 600`, `A3 student 800` and `total_cents` 2400. Afterwards `GET /api/seats?screening=1` shows A1, A2, A3 as `booked: true`.
9. `POST /api/book` for seats `A3` and `A4` returns 400 with `A3 is already booked`, and A4 stays free. Seats `B1, B1` return 400 (`listed twice`); seat `F1` returns 400 (`does not exist`); type `senior` returns 400 (`ticket type`); `customer_name` `"  "` returns 400 (`name`); empty `seats` returns 400; `screening_id` 99 returns 400 (`not found`).
10. `GET /api/bookings?screening=1` returns `{"bookings": [...]}` with booking 1 and its three seats.
11. `GET /api/report?screening=1` returns `capacity` 40, `sold` 3, `free` 37, `sold_by_type` `{"adult": 1, "child": 1, "student": 1}`, `revenue_cents` 2400, `bookings` 1.
12. `POST /api/cancel` with `{"booking_id": 1}` returns 200 and `{"id": 1, "screening_id": 1, "seats_freed": 3, "refund_cents": 2400}`. Repeating it returns 400 (`not found`). After it the report shows `sold` 0 and `revenue_cents` 0.
13. `GET /api/report?screening=abc` and `GET /api/seats` (no query) return 400 with a clear `error`. `GET /api/nope` returns 404 with an `error`.
14. A POST without `X-Token` or with a wrong token returns 403 and changes nothing. A POST with `Origin: http://evil.com` returns 403. Any request with `Host: evil.com` returns 403.
15. A POST with a body over 20 KB returns 413. A POST with invalid JSON, or a JSON array, returns 400. No response ever contains a Python traceback.
16. Data written through the API is visible to the CLI on the same `--db` file (e.g. `cinemabook --db F movie list` shows `1  Dune`) and vice versa.
17. `cinemabook web --help` exits 0. The other CLI commands behave exactly as before.
