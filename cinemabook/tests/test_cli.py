"""CLI tests: run cli.main([...]) and check output text and exit codes."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from cinemabook import cli, core

SRC = str(Path(__file__).resolve().parents[1] / "src")


def setup_dune(run, rows="5", seats="8"):
    assert run("movie", "add", "Dune")[0] == 0
    assert run("screening", "add", "1", "2026-12-20", "19:30", "--rows", rows, "--seats", seats)[0] == 0


def book_ana(run):
    return run("book", "1", "--name", "Ana Petrova", "A1", "a2:child", "A3:student")


# ---------------------------------------------------------------- movies

def test_movie_add(run):
    """1.1"""
    assert run("movie", "add", "Dune") == (0, "Added movie 1: Dune\n", "")


def test_movie_add_duplicate(run):
    """1.2"""
    run("movie", "add", "Dune")
    code, out, err = run("movie", "add", "dune")
    assert code == 1 and out == ""
    assert err.startswith("Error: ") and "already exists" in err


def test_movie_add_blank_and_long(run):
    """1.3"""
    code, _, err = run("movie", "add", "   ")
    assert code == 1 and "title" in err
    code, _, err = run("movie", "add", "x" * 101)
    assert code == 1 and err.startswith("Error: ")


def test_movie_list(run):
    """1.4"""
    run("movie", "add", "Dune")
    run("movie", "add", "Alien")
    assert run("movie", "list") == (0, "1  Dune\n2  Alien\n", "")


def test_movie_list_empty(run):
    """1.5"""
    assert run("movie", "list") == (0, "No movies yet.\n", "")


# ---------------------------------------------------------------- screenings

def test_screening_add(run, db):
    """2.1"""
    run("movie", "add", "Dune")
    code, out, _ = run("screening", "add", "1", "2026-12-20", "19:30", "--rows", "5", "--seats", "8")
    assert code == 0
    assert out == "Added screening 1: Dune on 2026-12-20 at 19:30 (5 rows x 8 seats)\n"
    s = core.get_screening(db, 1)
    assert (s["price_adult"], s["price_child"], s["price_student"]) == (1000, 600, 800)


def test_screening_add_prices(run, db):
    """2.2"""
    run("movie", "add", "Dune")
    code, _, _ = run("screening", "add", "1", "2026-12-20", "19:30", "--rows", "5", "--seats", "8",
                     "--adult", "12.50", "--child", "7", "--student", "9.5")
    assert code == 0
    s = core.get_screening(db, 1)
    assert (s["price_adult"], s["price_child"], s["price_student"]) == (1250, 700, 950)


def test_screening_add_unknown_movie(run):
    """2.3"""
    code, _, err = run("screening", "add", "99", "2026-12-20", "19:30", "--rows", "5", "--seats", "8")
    assert code == 1 and "not found" in err


@pytest.mark.parametrize("date, time", [("2026-02-30", "19:30"), ("20-12-2026", "19:30"),
                                        ("2026-12-20", "25:00"), ("2026-12-20", "7pm")])
def test_screening_add_bad_date_time(run, date, time):
    """2.4"""
    run("movie", "add", "Dune")
    code, _, err = run("screening", "add", "1", date, time, "--rows", "5", "--seats", "8")
    assert code == 1 and err.startswith("Error: ")


@pytest.mark.parametrize("rows, seats", [("0", "8"), ("27", "8"), ("5", "0"), ("5", "51")])
def test_screening_add_bad_size(run, rows, seats):
    """2.5"""
    run("movie", "add", "Dune")
    code, _, err = run("screening", "add", "1", "2026-12-20", "19:30", "--rows", rows, "--seats", seats)
    assert code == 1 and err.startswith("Error: ")


@pytest.mark.parametrize("price", ["-1", "abc", "10.505", "10000"])
def test_screening_add_bad_price(run, price):
    """2.6 (use --adult=... so '-1' is not read as an option)"""
    run("movie", "add", "Dune")
    code, _, err = run("screening", "add", "1", "2026-12-20", "19:30", "--rows", "5", "--seats", "8",
                       f"--adult={price}")
    assert code == 1 and err.startswith("Error: ")


@pytest.mark.parametrize("opt", ["--child", "--student"])
def test_screening_add_bad_price_other_types(run, opt):
    run("movie", "add", "Dune")
    code, _, _ = run("screening", "add", "1", "2026-12-20", "19:30", "--rows", "5", "--seats", "8",
                     f"{opt}=abc")
    assert code == 1


def test_screening_list(run):
    """2.7"""
    run("movie", "add", "Dune")
    run("movie", "add", "Alien")
    run("screening", "add", "1", "2026-12-20", "19:30", "--rows", "5", "--seats", "8")
    run("screening", "add", "2", "2026-12-19", "21:00", "--rows", "2", "--seats", "3")
    run("book", "1", "--name", "Ana", "A1", "A2")
    code, out, _ = run("screening", "list")
    assert code == 0
    assert out == ("2  2026-12-19 21:00  Alien  2x3  free 6/6\n"
                   "1  2026-12-20 19:30  Dune  5x8  free 38/40\n")
    code, out, _ = run("screening", "list", "--movie", "1")
    assert code == 0 and out == "1  2026-12-20 19:30  Dune  5x8  free 38/40\n"


def test_screening_list_example_line(run):
    """2.7 exact example line"""
    setup_dune(run)
    assert run("screening", "list") == (0, "1  2026-12-20 19:30  Dune  5x8  free 40/40\n", "")


def test_screening_list_empty(run):
    """2.8"""
    assert run("screening", "list") == (0, "No screenings yet.\n", "")


# ---------------------------------------------------------------- seat map

def test_seats_exact(run):
    """3.1"""
    setup_dune(run, rows="3", seats="4")
    assert run("book", "1", "--name", "Ana", "A2")[0] == 0
    assert run("book", "1", "--name", "Bob", "C4")[0] == 0
    code, out, _ = run("seats", "1")
    assert code == 0
    assert out == (
        "Screening 1: Dune on 2026-12-20 at 19:30\n"
        "    SCREEN\n"
        "    1  2  3  4\n"
        "A   .  X  .  .\n"
        "B   .  .  .  .\n"
        "C   .  .  .  X\n"
        "Legend: . free, X booked\n"
    )


def test_seats_not_found(run):
    """3.2"""
    code, _, err = run("seats", "99")
    assert code == 1 and "not found" in err


# ---------------------------------------------------------------- booking

def test_book_exact(run):
    """4.1"""
    setup_dune(run)
    assert book_ana(run) == (0, "Booking 1 for Ana Petrova\n  A1 adult 10.00\n  A2 child 6.00\n"
                                "  A3 student 8.00\nTotal: 24.00\n", "")


def test_book_taken_all_or_nothing(run, db):
    """4.2"""
    setup_dune(run)
    book_ana(run)
    code, out, err = run("book", "1", "--name", "Bob", "A3", "A4")
    assert code == 1 and out == "" and "A3 is already booked" in err
    a4 = core.seat_map(db, 1)["rows"][0]["seats"][3]
    assert a4["booked"] is False


def test_book_listed_twice(run):
    """4.3"""
    setup_dune(run)
    code, _, err = run("book", "1", "--name", "Bob", "B1", "B1")
    assert code == 1 and "listed twice" in err


@pytest.mark.parametrize("seat", ["F1", "A9"])
def test_book_seat_does_not_exist(run, seat):
    """4.4"""
    setup_dune(run)
    code, _, err = run("book", "1", "--name", "Bob", seat)
    assert code == 1 and "does not exist" in err


def test_book_bad_ticket_type_and_seat(run):
    """4.5"""
    setup_dune(run)
    code, _, err = run("book", "1", "--name", "Bob", "B1:senior")
    assert code == 1 and "ticket type" in err
    code, _, err = run("book", "1", "--name", "Bob", "1A")
    assert code == 1 and err.startswith("Error: ")


def test_book_blank_name(run):
    """4.6"""
    setup_dune(run)
    code, _, err = run("book", "1", "--name", "  ", "B1")
    assert code == 1 and "name" in err


def test_book_unknown_screening(run):
    """4.7"""
    code, _, err = run("book", "99", "--name", "Bob", "A1")
    assert code == 1 and "not found" in err


def test_book_same_seat_two_screenings(run):
    """4.9"""
    setup_dune(run)
    run("screening", "add", "1", "2026-12-21", "19:30", "--rows", "5", "--seats", "8")
    assert run("book", "1", "--name", "Ana", "A1")[0] == 0
    assert run("book", "2", "--name", "Bob", "A1")[0] == 0


def test_bookings_list(run):
    """4.10"""
    setup_dune(run)
    assert run("bookings", "1") == (0, "No bookings yet.\n", "")
    book_ana(run)
    run("book", "1", "--name", "Bob", "B2:child")
    assert run("bookings", "1") == (0, "1  Ana Petrova  A1 A2 A3  24.00\n2  Bob  B2  6.00\n", "")


def test_bookings_unknown_screening(run):
    code, _, err = run("bookings", "99")
    assert code == 1 and "not found" in err


def test_book_missing_name_is_usage_error(run):
    setup_dune(run)
    assert run("book", "1", "A1")[0] == 2


# ---------------------------------------------------------------- cancel

def test_cancel(run):
    """5.1 / 5.2 / 5.3"""
    setup_dune(run)
    book_ana(run)
    assert run("cancel", "1") == (0, "Cancelled booking 1 (3 seats freed)\n", "")
    assert run("book", "1", "--name", "Bob", "A1")[0] == 0
    code, out, _ = run("bookings", "1")
    assert code == 0 and out == "2  Bob  A1  10.00\n"
    code, _, err = run("cancel", "1")
    assert code == 1 and "not found" in err
    code, _, err = run("cancel", "99")
    assert code == 1 and "not found" in err


# ---------------------------------------------------------------- report

def test_report_exact(run):
    """6.1"""
    setup_dune(run)
    book_ana(run)
    assert run("report", "1") == (0, "Screening 1: Dune on 2026-12-20 at 19:30\nCapacity: 40\n"
                                     "Sold: 3 (adult 1, child 1, student 1)\nFree: 37\n"
                                     "Revenue: 24.00\n", "")


def test_report_empty(run):
    """6.2"""
    setup_dune(run)
    code, out, _ = run("report", "1")
    assert code == 0
    assert "Sold: 0 (adult 0, child 0, student 0)\n" in out
    assert "Free: 40\n" in out and "Revenue: 0.00\n" in out


def test_report_after_cancel(run):
    """6.3"""
    setup_dune(run)
    book_ana(run)
    run("cancel", "1")
    code, out, _ = run("report", "1")
    assert code == 0
    assert "Sold: 0 (adult 0, child 0, student 0)" in out and "Revenue: 0.00" in out


def test_report_not_found(run):
    """6.4"""
    code, _, err = run("report", "99")
    assert code == 1 and "not found" in err


# ---------------------------------------------------------------- cross-cutting

def test_usage_errors_exit_2(run):
    assert run()[0] == 2
    assert run("nope")[0] == 2
    assert run("seats", "abc")[0] == 2
    assert run("screening", "add", "1", "2026-12-20", "19:30")[0] == 2  # missing --rows/--seats


def test_help_exits_0(capsys):
    assert cli.main(["--help"]) == 0
    assert "usage" in capsys.readouterr().out.lower()


def test_python_m_help():
    env = dict(os.environ, PYTHONPATH=SRC)
    result = subprocess.run([sys.executable, "-m", "cinemabook", "--help"],
                            capture_output=True, text=True, env=env, timeout=60)
    assert result.returncode == 0
    assert "cinemabook" in result.stdout


def test_python_m_error_exit_code(tmp_path):
    env = dict(os.environ, PYTHONPATH=SRC)
    env.pop("CINEMABOOK_DB", None)
    result = subprocess.run([sys.executable, "-m", "cinemabook", "--db", str(tmp_path / "x.db"),
                             "report", "99"], capture_output=True, text=True, env=env, timeout=60)
    assert result.returncode == 1
    assert result.stderr.startswith("Error: ") and "not found" in result.stderr


def test_env_var_selects_db(tmp_path, monkeypatch, capsys):
    env_db = tmp_path / "env.db"
    monkeypatch.setenv("CINEMABOOK_DB", str(env_db))
    assert cli.main(["movie", "add", "Dune"]) == 0
    capsys.readouterr()
    assert env_db.exists()
    assert core.list_movies(env_db) == [{"id": 1, "title": "Dune"}]


def test_db_option_wins_over_env(tmp_path, monkeypatch, capsys):
    env_db = tmp_path / "env.db"
    cli_db = tmp_path / "cli.db"
    monkeypatch.setenv("CINEMABOOK_DB", str(env_db))
    assert cli.main(["--db", str(cli_db), "movie", "add", "Dune"]) == 0
    # --db after the subcommand also works
    assert cli.main(["movie", "list", "--db", str(cli_db)]) == 0
    out = capsys.readouterr().out
    assert "1  Dune" in out
    assert cli_db.exists()
    assert not env_db.exists()


def test_default_db_in_cwd(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["movie", "list"]) == 0
    capsys.readouterr()
    assert (tmp_path / "cinemabook.db").exists()


def test_db_in_missing_folder_is_clean_error(tmp_path, capsys):
    bad = tmp_path / "no" / "such" / "dir" / "x.db"
    assert cli.main(["--db", str(bad), "movie", "list"]) == 1
    assert capsys.readouterr().err.startswith("Error: ")
