"""Acceptance-criteria tests for ticketsort (docs/PLAN.md).

Tests call main() in-process where possible and use subprocess only for
persistence across processes and for `python -m ticketsort`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ticketsort import core, storage
from ticketsort.cli import main
from ticketsort.core import (
    TicketSortError,
    add_movie,
    add_ticket,
    import_tickets,
    list_movies,
    list_tickets,
    remove_movie,
    sort_tickets,
)
from ticketsort.storage import load_store, resolve_store_path, save_store

SRC_DIR = Path(__file__).resolve().parents[1] / "src"


# ---------------------------------------------------------------- helpers

@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """Make sure the developer's TICKETSORT_DATA does not leak into tests."""
    monkeypatch.delenv("TICKETSORT_DATA", raising=False)


@pytest.fixture
def store(tmp_path) -> Path:
    return tmp_path / "store.json"


def run(capsys, path: Path, *args: str):
    """Run the CLI in-process with --data PATH and return (code, stdout, stderr)."""
    code = main(["--data", str(path), *args])
    out, err = capsys.readouterr()
    return code, out, err


def sub_env(extra: dict | None = None) -> dict:
    env = os.environ.copy()
    env.pop("TICKETSORT_DATA", None)
    env["PYTHONPATH"] = str(SRC_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    if extra:
        env.update(extra)
    return env


def run_proc(cwd: Path, *args: str, env: dict | None = None):
    """Run `python -m ticketsort ARGS` in a new process."""
    return subprocess.run(
        [sys.executable, "-m", "ticketsort", *args],
        cwd=str(cwd),
        env=sub_env(env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def seed_plan_store(path: Path) -> None:
    """The store used by the sort acceptance criteria."""
    save_store(
        path,
        {
            "movies": {"AVT": "Avatar", "TIT": "Titanic", "AV": "Av test"},
            "tickets": ["AVT-0002", "AVT-0001", "TIT-0100", "AV-0009", "ZZZ-1"],
        },
    )


PLAN_SORT_LINES = [
    "AV  Av test (1 ticket)",
    "  AV-0009",
    "AVT  Avatar (2 tickets)",
    "  AVT-0001",
    "  AVT-0002",
    "TIT  Titanic (1 ticket)",
    "  TIT-0100",
    "UNSORTED (1 ticket)",
    "  ZZZ-1",
]


# ------------------------------------------------- Feature 1: movie management

def test_f1_1_movie_add_prints_confirmation(store, capsys):
    code, out, err = run(capsys, store, "movie", "add", "AVT", "Avatar")
    assert code == 0
    assert out == "Added movie AVT: Avatar\n"
    assert err == ""


def test_f1_2_movie_add_duplicate_different_case_is_error(store, capsys):
    run(capsys, store, "movie", "add", "AVT", "Avatar")
    code, out, err = run(capsys, store, "movie", "add", "avt", "Other")
    assert code == 1
    assert "already exists" in err
    assert out == ""


def test_f1_3_movie_add_code_with_space_is_invalid(store, capsys):
    code, out, err = run(capsys, store, "movie", "add", "A V", "X")
    assert code == 1
    assert "invalid movie code" in err
    assert "Traceback" not in err


def test_f1_4_movie_add_11_chars_rejected(store, capsys):
    code, _, err = run(capsys, store, "movie", "add", "ABCDEFGHIJK", "X")
    assert code == 1
    assert "invalid movie code" in err


def test_f1_4_movie_add_10_chars_accepted_boundary(store, capsys):
    code, out, _ = run(capsys, store, "movie", "add", "ABCDEFGHIJ", "X")
    assert code == 0
    assert "Added movie ABCDEFGHIJ" in out


@pytest.mark.parametrize("bad", ["", "AV-T", "AVT!", "ÄVT"])
def test_f1_3_movie_add_other_invalid_codes(store, capsys, bad):
    code, _, err = run(capsys, store, "movie", "add", bad, "X")
    assert code == 1
    assert "invalid movie code" in err


def test_f1_5_movie_add_blank_title_rejected(store, capsys):
    code, _, err = run(capsys, store, "movie", "add", "TIT", "   ")
    assert code == 1
    assert "title" in err


def test_f1_5_movie_title_length_boundaries(store, capsys):
    assert run(capsys, store, "movie", "add", "AAA", "t" * 100)[0] == 0
    code, _, err = run(capsys, store, "movie", "add", "BBB", "t" * 101)
    assert code == 1
    assert "title" in err


def test_f1_6_movie_list_two_movies_sorted_by_code(store, capsys):
    run(capsys, store, "movie", "add", "TIT", "Titanic")
    run(capsys, store, "movie", "add", "AVT", "Avatar")
    code, out, _ = run(capsys, store, "movie", "list")
    assert code == 0
    assert out.splitlines() == ["AVT  Avatar", "TIT  Titanic"]


def test_f1_7_movie_list_empty(store, capsys):
    code, out, _ = run(capsys, store, "movie", "list")
    assert code == 0
    assert out == "No movies yet.\n"


def test_f1_8_movie_remove_then_list_hides_it(store, capsys):
    run(capsys, store, "movie", "add", "AVT", "Avatar")
    code, out, _ = run(capsys, store, "movie", "remove", "AVT")
    assert code == 0
    assert out == "Removed movie AVT\n"
    _, out, _ = run(capsys, store, "movie", "list")
    assert "AVT" not in out
    assert out == "No movies yet.\n"


def test_f1_8_removed_movie_tickets_become_unsorted(store, capsys):
    run(capsys, store, "ticket", "add", "AVT-0001")
    run(capsys, store, "movie", "add", "AVT", "Avatar")
    run(capsys, store, "movie", "remove", "AVT")
    code, out, _ = run(capsys, store, "sort")
    assert code == 0
    assert out.splitlines()[-2:] == ["UNSORTED (1 ticket)", "  AVT-0001"]


def test_f1_9_movie_remove_unknown_is_error(store, capsys):
    code, out, err = run(capsys, store, "movie", "remove", "ZZZ")
    assert code == 1
    assert "not found" in err
    assert out == ""


def test_f1_movie_title_is_stripped(store, capsys):
    run(capsys, store, "movie", "add", "avt", "  Avatar  ")
    _, out, _ = run(capsys, store, "movie", "list")
    assert out == "AVT  Avatar\n"


# ------------------------------------------------- Feature 2: ticket intake

def test_f2_1_ticket_add_prints_confirmation(store, capsys):
    code, out, err = run(capsys, store, "ticket", "add", "AVT-0001")
    assert code == 0
    assert out == "Added ticket AVT-0001\n"
    assert err == ""


def test_f2_2_ticket_add_duplicate_lowercase_is_error(store, capsys):
    run(capsys, store, "ticket", "add", "AVT-0001")
    code, out, err = run(capsys, store, "ticket", "add", "avt-0001")
    assert code == 1
    assert "already exists" in err
    assert out == ""


def test_f2_3_ticket_add_with_space_is_invalid(store, capsys):
    code, _, err = run(capsys, store, "ticket", "add", "AVT 0001")
    assert code == 1
    assert "invalid ticket code" in err


@pytest.mark.parametrize("bad", ["", "AVT_0001", "AVT.1", "AVT/1", "ŽAVT-1"])
def test_f2_3_ticket_add_other_invalid_codes(store, capsys, bad):
    code, _, err = run(capsys, store, "ticket", "add", bad)
    assert code == 1
    assert "invalid ticket code" in err


def test_f2_ticket_length_boundaries(store, capsys):
    ok = "A" * 30
    assert run(capsys, store, "ticket", "add", ok)[0] == 0
    code, _, err = run(capsys, store, "ticket", "add", "A" * 31)
    assert code == 1
    assert "invalid ticket code" in err


def test_f2_ticket_hyphen_allowed_and_stored_uppercase(store, capsys):
    code, out, _ = run(capsys, store, "ticket", "add", "avt-0009")
    assert code == 0
    assert out == "Added ticket AVT-0009\n"
    assert load_store(store)["tickets"] == ["AVT-0009"]


def test_f2_4_import_sample_file(store, tmp_path, capsys):
    f = tmp_path / "in.txt"
    f.write_text("AVT-0002\n\nAVT-0003\nAVT-0002\nbad code!\n", encoding="utf-8")
    code, out, err = run(capsys, store, "ticket", "import", str(f))
    assert code == 0
    assert out == "Imported 2 tickets, skipped 1 duplicate, 1 invalid line.\n"
    assert "line 5: invalid ticket code" in err
    assert load_store(store)["tickets"] == ["AVT-0002", "AVT-0003"]


def test_f2_4_import_counts_duplicates_already_in_store(store, tmp_path, capsys):
    run(capsys, store, "ticket", "add", "AVT-0002")
    f = tmp_path / "in.txt"
    f.write_text("avt-0002\nAVT-0003\n", encoding="utf-8")
    code, out, _ = run(capsys, store, "ticket", "import", str(f))
    assert code == 0
    assert out == "Imported 1 ticket, skipped 1 duplicate, 0 invalid lines.\n"
    assert sorted(load_store(store)["tickets"]) == ["AVT-0002", "AVT-0003"]


def test_f2_4_import_crlf_and_bom(store, tmp_path, capsys):
    f = tmp_path / "in.txt"
    f.write_bytes("﻿AVT-0001\r\nAVT-0002\r\n".encode("utf-8"))
    code, out, _ = run(capsys, store, "ticket", "import", str(f))
    assert code == 0
    assert out == "Imported 2 tickets, skipped 0 duplicates, 0 invalid lines.\n"


def test_f2_4_import_non_utf8_is_clean_error(store, tmp_path, capsys):
    f = tmp_path / "bad.txt"
    f.write_bytes(b"AVT-0001\n\xff\xfe\x00\n")
    code, out, err = run(capsys, store, "ticket", "import", str(f))
    assert code == 1
    assert "Traceback" not in err
    assert "UTF-8" in err


def test_f2_5_import_missing_file(store, tmp_path, capsys):
    code, out, err = run(capsys, store, "ticket", "import", str(tmp_path / "missing.txt"))
    assert code == 1
    assert "file not found" in err
    assert out == ""


def test_f2_6_ticket_list_empty(store, capsys):
    code, out, _ = run(capsys, store, "ticket", "list")
    assert code == 0
    assert out == "No tickets yet.\n"


def test_f2_ticket_list_sorted_one_per_line(store, capsys):
    for c in ["TIT-0100", "AVT-0002", "AVT-0001"]:
        run(capsys, store, "ticket", "add", c)
    code, out, _ = run(capsys, store, "ticket", "list")
    assert code == 0
    assert out.splitlines() == ["AVT-0001", "AVT-0002", "TIT-0100"]


# --------------------------------------------- Feature 3: sorting tickets

def test_f3_1_sort_exact_output(store, capsys):
    seed_plan_store(store)
    code, out, err = run(capsys, store, "sort")
    assert code == 0
    assert out == "\n".join(PLAN_SORT_LINES) + "\n"
    assert err == ""


def test_f3_2_movie_without_tickets_shows_zero(store, capsys):
    save_store(store, {"movies": {"AVT": "Avatar"}, "tickets": []})
    code, out, _ = run(capsys, store, "sort")
    assert code == 0
    assert out.splitlines() == ["AVT  Avatar (0 tickets)", "UNSORTED (0 tickets)"]


def test_f3_3_no_movies_all_unsorted(store, capsys):
    save_store(store, {"movies": {}, "tickets": ["AVT-0002", "AVT-0001"]})
    code, out, _ = run(capsys, store, "sort")
    assert code == 0
    assert out.splitlines() == ["UNSORTED (2 tickets)", "  AVT-0001", "  AVT-0002"]


def test_f3_4_empty_store_sort(store, capsys):
    code, out, _ = run(capsys, store, "sort")
    assert code == 0
    assert out == "No tickets yet.\n"


def test_f3_5_sort_tickets_returns_json_serialisable_dict(store):
    seed_plan_store(store)
    result = sort_tickets(store)
    assert set(result) == {"groups", "unsorted"}
    assert result["unsorted"] == ["ZZZ-1"]
    assert result["groups"][1] == {
        "code": "AVT",
        "title": "Avatar",
        "tickets": ["AVT-0001", "AVT-0002"],
    }
    assert set(result["groups"][0]) == {"code", "title", "tickets"}
    json.dumps(result)


def test_f3_6_case_insensitive_matching(store, capsys):
    # Lowercase ticket written by hand into the JSON file (not via the CLI).
    save_store(store, {"movies": {"AVT": "Avatar"}, "tickets": ["avt-0005"]})
    result = sort_tickets(store)
    assert result["groups"][0]["tickets"] == ["avt-0005"]
    assert result["unsorted"] == []


def test_f3_6_case_insensitive_matching_via_cli(store, capsys):
    run(capsys, store, "movie", "add", "AVT", "Avatar")
    run(capsys, store, "ticket", "add", "avt-0005")
    _, out, _ = run(capsys, store, "sort")
    assert out.splitlines() == ["AVT  Avatar (1 ticket)", "  AVT-0005", "UNSORTED (0 tickets)"]


def test_f3_longest_prefix_wins_regardless_of_movie_order(store):
    save_store(
        store,
        {"movies": {"AVT": "Avatar", "AV": "Av"}, "tickets": ["AVT-1", "AV-1"]},
    )
    result = sort_tickets(store)
    by_code = {g["code"]: g["tickets"] for g in result["groups"]}
    assert by_code == {"AV": ["AV-1"], "AVT": ["AVT-1"]}


def test_f3_edge_digit_prefix_movies(store):
    save_store(
        store,
        {"movies": {"T1": "One", "T10": "Ten"}, "tickets": ["T10-0001", "T1-0001", "T2-1"]},
    )
    by_code = {g["code"]: g["tickets"] for g in sort_tickets(store)["groups"]}
    assert by_code == {"T1": ["T1-0001"], "T10": ["T10-0001"]}
    assert sort_tickets(store)["unsorted"] == ["T2-1"]


def test_f3_edge_ticket_equal_to_movie_code_matches(store):
    save_store(store, {"movies": {"ZZZ": "Zed"}, "tickets": ["ZZZ"]})
    assert sort_tickets(store)["groups"][0]["tickets"] == ["ZZZ"]


def test_f3_edge_large_import_and_sort(store, tmp_path, capsys):
    f = tmp_path / "big.txt"
    f.write_text("".join(f"AVT-{i:05d}\n" for i in range(5000)), encoding="utf-8")
    run(capsys, store, "movie", "add", "AVT", "Avatar")
    code, out, _ = run(capsys, store, "ticket", "import", str(f))
    assert code == 0
    assert out.startswith("Imported 5000 tickets, skipped 0 duplicates")
    result = sort_tickets(store)
    assert len(result["groups"][0]["tickets"]) == 5000
    assert result["unsorted"] == []


# ------------------------------------------------- Feature 4: persistence

def test_f4_1_persists_across_processes(tmp_path):
    p1 = run_proc(tmp_path, "movie", "add", "AVT", "Avatar")
    assert p1.returncode == 0, p1.stderr
    p2 = run_proc(tmp_path, "movie", "list")
    assert p2.returncode == 0, p2.stderr
    assert "AVT  Avatar" in p2.stdout
    assert (tmp_path / "ticketsort-data.json").exists()


def test_f4_2_store_file_layout(store, capsys):
    run(capsys, store, "movie", "add", "AVT", "Avatar")
    run(capsys, store, "ticket", "add", "AVT-0001")
    data = json.loads(store.read_text(encoding="utf-8"))
    assert isinstance(data["movies"], dict)
    assert isinstance(data["tickets"], list)
    assert data == {"movies": {"AVT": "Avatar"}, "tickets": ["AVT-0001"]}


@pytest.mark.parametrize(
    "args",
    [["movie", "list"], ["ticket", "list"], ["sort"]],
)
def test_f4_3_read_commands_do_not_create_missing_file(store, capsys, args):
    code, _, _ = run(capsys, store, *args)
    assert code == 0
    assert not store.exists()


@pytest.mark.parametrize(
    "args",
    [["movie", "add", "AVT", "Avatar"], ["ticket", "add", "AVT-1"]],
)
def test_f4_3_write_commands_create_file(store, capsys, args):
    assert not store.exists()
    code, _, _ = run(capsys, store, *args)
    assert code == 0
    assert store.exists()


CORRUPT_TEXTS = [
    "{not json",
    "",
    "[]",
    '{"movies": [], "tickets": []}',
    '{"movies": {}, "tickets": "AVT-1"}',
    '{"movies": {}}',
]


@pytest.mark.parametrize("text", CORRUPT_TEXTS)
def test_f4_4_corrupt_store_every_command_fails_and_file_untouched(store, tmp_path, capsys, text):
    store.write_text(text, encoding="utf-8")
    imp = tmp_path / "in.txt"
    imp.write_text("AVT-0001\n", encoding="utf-8")
    commands = [
        ["movie", "list"],
        ["movie", "add", "AVT", "Avatar"],
        ["movie", "remove", "AVT"],
        ["ticket", "add", "AVT-0001"],
        ["ticket", "list"],
        ["ticket", "import", str(imp)],
        ["sort"],
    ]
    for args in commands:
        code, out, err = run(capsys, store, *args)
        assert code == 1, args
        assert "corrupt" in err or "could not read" in err, (args, err)
        assert "Traceback" not in err
        assert store.read_text(encoding="utf-8") == text, args


# --- data path resolution

def test_f4_5_flag_is_used(tmp_path, capsys, monkeypatch):
    other = tmp_path / "other.json"
    code = main(["--data", str(other), "movie", "add", "AVT", "Avatar"])
    assert code == 0
    assert other.exists()
    assert "AVT" in other.read_text(encoding="utf-8")


def test_f4_5_env_var_used_without_flag(tmp_path, monkeypatch, capsys):
    other = tmp_path / "envstore.json"
    monkeypatch.setenv("TICKETSORT_DATA", str(other))
    monkeypatch.chdir(tmp_path)
    assert main(["movie", "add", "AVT", "Avatar"]) == 0
    assert other.exists()
    assert not (tmp_path / "ticketsort-data.json").exists()


def test_f4_5_flag_wins_over_env_var(tmp_path, monkeypatch, capsys):
    env_file = tmp_path / "env.json"
    flag_file = tmp_path / "flag.json"
    monkeypatch.setenv("TICKETSORT_DATA", str(env_file))
    assert main(["--data", str(flag_file), "movie", "add", "AVT", "Avatar"]) == 0
    assert flag_file.exists()
    assert not env_file.exists()


def test_f4_5_default_path_in_cwd(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["ticket", "add", "AVT-1"]) == 0
    assert (tmp_path / "ticketsort-data.json").exists()


def test_f4_5_resolve_store_path_precedence(monkeypatch):
    assert resolve_store_path(None) == Path("ticketsort-data.json")
    monkeypatch.setenv("TICKETSORT_DATA", "env.json")
    assert resolve_store_path(None) == Path("env.json")
    assert resolve_store_path("flag.json") == Path("flag.json")


def test_f4_5_data_flag_accepted_after_subcommand(tmp_path, capsys):
    target = tmp_path / "late.json"
    assert main(["movie", "add", "AVT", "Avatar", "--data", str(target)]) == 0
    assert target.exists()


# --- atomic save

def test_f4_6_save_writes_temp_in_same_folder_then_replaces(tmp_path, monkeypatch):
    target = tmp_path / "store.json"
    calls: list[tuple[str, str]] = []
    real_replace = os.replace

    def spy(src, dst):
        calls.append((str(src), str(dst)))
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    save_store(target, {"movies": {"AVT": "Avatar"}, "tickets": []})
    assert len(calls) == 1
    src, dst = calls[0]
    assert Path(dst) == target
    assert Path(src).parent == tmp_path
    assert Path(src) != target
    assert json.loads(target.read_text(encoding="utf-8")) == {"movies": {"AVT": "Avatar"}, "tickets": []}
    assert [p.name for p in tmp_path.iterdir()] == ["store.json"]


def test_f4_6_failed_write_keeps_old_file_and_cleans_temp(tmp_path, monkeypatch, capsys):
    target = tmp_path / "store.json"
    save_store(target, {"movies": {"AVT": "Avatar"}, "tickets": ["AVT-1"]})
    before = target.read_bytes()

    def boom(src, dst):
        raise OSError(13, "Access denied")

    monkeypatch.setattr(os, "replace", boom)
    code = main(["--data", str(target), "ticket", "add", "AVT-2"])
    err = capsys.readouterr().err
    assert code == 1
    assert "could not write" in err
    assert "Traceback" not in err
    assert target.read_bytes() == before
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "store.json"]
    assert leftovers == []


def test_f4_6_failed_write_raises_ticketsort_error_in_core(tmp_path, monkeypatch):
    target = tmp_path / "store.json"
    save_store(target, {"movies": {}, "tickets": []})
    monkeypatch.setattr(os, "replace", lambda s, d: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(TicketSortError):
        add_movie(target, "AVT", "Avatar")
    assert load_store(target) == {"movies": {}, "tickets": []}


# ------------------------------------------- Feature 5: command line interface

def test_f5_1_top_help_lists_subcommands(capsys):
    code = main(["--help"])
    out = capsys.readouterr().out
    assert code == 0
    for word in ("movie", "ticket", "sort"):
        assert word in out


def test_f5_1_python_m_help_subprocess(tmp_path):
    p = run_proc(tmp_path, "--help")
    assert p.returncode == 0, p.stderr
    assert "movie" in p.stdout and "ticket" in p.stdout and "sort" in p.stdout


def test_f5_2_movie_without_action_exits_2(capsys):
    code = main(["movie"])
    captured = capsys.readouterr()
    assert code == 2
    assert "movie" in (captured.out + captured.err)


def test_f5_3_unknown_command_exits_2(capsys):
    code = main(["foo"])
    assert code == 2


def test_f5_4_user_error_no_traceback_subprocess(tmp_path):
    p = run_proc(tmp_path, "movie", "add", "A V", "X")
    assert p.returncode == 1
    assert "Traceback" not in p.stderr
    assert p.stderr.strip() != ""
    assert p.stdout == ""


def test_f5_5_no_arguments_prints_help_exit_2(capsys):
    code = main([])
    captured = capsys.readouterr()
    assert code == 2
    assert "usage" in (captured.out + captured.err).lower()


def test_f5_6_main_returns_int(store, capsys):
    assert isinstance(main(["--data", str(store), "sort"]), int)
    capsys.readouterr()


def test_f5_console_script_exit_code(tmp_path):
    exe_dir = Path(sys.executable).parent
    candidates = [exe_dir / "ticketsort.exe", exe_dir / "ticketsort"]
    script = next((c for c in candidates if c.exists()), None)
    if script is None:
        pytest.skip("console script not installed in this venv")
    env = sub_env()
    p = subprocess.run(
        [str(script), "--data", str(tmp_path / "s.json"), "movie", "add", "A V", "X"],
        cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=60,
    )
    assert p.returncode == 1
    assert "Traceback" not in p.stderr


# ------------------------------------------- Feature 6: core API

def test_f6_1_core_imports_work():
    from ticketsort.core import add_movie as am, sort_tickets as st, TicketSortError as tse  # noqa: F401
    assert issubclass(tse, ValueError)


def test_f6_2_add_movie_returns_normalised_dict(store):
    assert add_movie(store, "avt", "Avatar") == {"code": "AVT", "title": "Avatar"}


def test_f6_3_add_movie_duplicate_raises(store):
    add_movie(store, "avt", "Avatar")
    with pytest.raises(TicketSortError):
        add_movie(store, "AVT", "Again")


def test_f6_4_import_tickets_return_shape(store, tmp_path):
    f = tmp_path / "in.txt"
    f.write_text("AVT-0002\n\nAVT-0003\nAVT-0002\nbad code!\n", encoding="utf-8")
    result = import_tickets(store, f)
    assert result == {"imported": 2, "skipped_duplicates": 1, "invalid_lines": [5]}
    assert isinstance(result["imported"], int)
    assert all(isinstance(n, int) for n in result["invalid_lines"])


def test_f6_4_import_tickets_accepts_str_path(store, tmp_path):
    f = tmp_path / "in.txt"
    f.write_text("AVT-1\n", encoding="utf-8")
    assert import_tickets(store, str(f))["imported"] == 1


def test_f6_5_core_functions_do_not_print(store, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["not-used", "--garbage"])
    f = tmp_path / "in.txt"
    f.write_text("AVT-0001\n", encoding="utf-8")
    add_movie(store, "AVT", "Avatar")
    list_movies(store)
    add_ticket(store, "AVT-0002")
    import_tickets(store, f)
    list_tickets(store)
    sort_tickets(store)
    remove_movie(store, "AVT")
    with pytest.raises(TicketSortError):
        add_movie(store, "bad code", "X")
    out, err = capsys.readouterr()
    assert out == "" and err == ""


def test_f6_core_public_functions_exist():
    for name in [
        "list_movies", "add_movie", "remove_movie", "list_tickets",
        "add_ticket", "import_tickets", "sort_tickets",
    ]:
        assert callable(getattr(core, name))


def test_f6_wrong_type_none_code_is_rejected(store):
    # None is not a movie code. Coercing it with str() would store "NONE",
    # which is a silent wrong result for the web page (JSON null).
    with pytest.raises(TicketSortError):
        add_movie(store, None, "Avatar")


def test_f6_wrong_type_none_title_is_rejected(store):
    with pytest.raises(TicketSortError):
        add_movie(store, "AVT", None)


def test_f6_missing_import_file_raises(store, tmp_path):
    with pytest.raises(TicketSortError, match="file not found"):
        import_tickets(store, tmp_path / "nope.txt")


def test_f6_movie_code_with_newline_rejected(store):
    with pytest.raises(TicketSortError):
        add_movie(store, "AV\nT", "Avatar")


# ------------------------------------------- Error-type sanity

def test_ticketsort_error_is_value_error():
    assert issubclass(TicketSortError, ValueError)


def test_save_and_load_round_trip(store):
    data = {"movies": {"AVT": "Avatar Ž"}, "tickets": ["AVT-1"]}
    save_store(store, data)
    assert load_store(store) == data
