"""CLI tests: call cli.main([...]) and check output and exit codes (F1-F6)."""

import json
import subprocess
import sys

import pytest

from conftest import read_json
from recipebox import cli

PANCAKES_ADD = ["add", "Pancakes", "--servings", "2", "--ingredient", "200 g flour",
                "--ingredient", "2 eggs", "--ingredient", "300 ml milk"]


# ---------------------------------------------------------------- F1 add

def test_add_pancakes(db, run):
    code, out, err = run(*PANCAKES_ADD)
    assert code == 0
    assert out == "Added recipe 'Pancakes' (2 servings, 3 ingredients).\n"
    assert err == ""
    data = read_json(db)
    assert data["version"] == 1
    r = data["recipes"][0]
    assert r["name"] == "Pancakes" and r["servings"] == 2
    assert r["ingredients"] == [
        {"name": "flour", "quantity": 200, "unit": "g"},
        {"name": "eggs", "quantity": 2, "unit": ""},
        {"name": "milk", "quantity": 300, "unit": "ml"},
    ]


def test_add_duplicate_case_insensitive(pancakes, run):
    before = pancakes.read_bytes()
    code, out, err = run("add", "pancakes", "--servings", "1", "--ingredient", "1 egg")
    assert code == 1
    assert out == ""
    assert err.strip() == "Error: recipe 'pancakes' already exists"
    assert pancakes.read_bytes() == before


@pytest.mark.parametrize("servings", ["0", "-1", "1.5", "two", ""])
def test_add_bad_servings(db, run, servings):
    code, out, err = run("add", "X", "--servings", servings, "--ingredient", "1 egg")
    assert code == 1
    assert err.startswith("Error: ")
    assert not db.exists()


def test_add_requires_ingredient(db, run):
    code, _, err = run("add", "X", "--servings", "2")
    assert code == 1
    assert err.startswith("Error: ")
    assert not db.exists()


def test_add_invalid_quantity_message(db, run):
    code, _, err = run("add", "X", "--servings", "2", "--ingredient", "abc flour")
    assert code == 1
    assert err.strip() == "Error: invalid quantity 'abc' in 'abc flour'"


def test_add_mixed_number_cups(db, run):
    code, _, _ = run("add", "Milkshake", "--servings", "1", "--ingredient", "1 1/2 cups milk")
    assert code == 0
    assert read_json(db)["recipes"][0]["ingredients"] == [
        {"name": "milk", "quantity": 1.5, "unit": "cup"}]


def test_add_missing_ingredient_name(db, run):
    code, _, err = run("add", "X", "--servings", "2", "--ingredient", "200 g")
    assert code == 1
    assert err.startswith("Error: ")
    assert not db.exists()


def test_add_with_notes_and_show(db, run):
    run("add", "Tea", "--servings", "1", "--ingredient", "1 cup water", "--notes", "Steep 3 min")
    code, out, _ = run("show", "tea")
    assert code == 0
    assert out == "Tea (1 servings)\n- 1 cup water\nNotes: Steep 3 min\n"


def test_add_unicode_name(db, run):
    code, out, _ = run("add", "Crème brûlée", "--servings", "4", "--ingredient", "100 g sugar")
    assert code == 0
    assert "Crème brûlée" in db.read_text(encoding="utf-8")


def test_argparse_usage_error_exit_2(db):
    with pytest.raises(SystemExit) as exc:
        cli.main(["add", "X"])  # missing --servings
    assert exc.value.code == 2


# ---------------------------------------------------------------- F2 list / show

def test_list_empty(db, run):
    code, out, _ = run("list")
    assert code == 0
    assert out == "No recipes yet.\n"


def test_list_sorted_case_insensitive(pancakes, run):
    run("add", "apple pie", "--servings", "8", "--ingredient", "6 apples")
    run("add", "Omelette", "--servings", "1", "--ingredient", "3 eggs")
    code, out, _ = run("list")
    assert code == 0
    assert out.splitlines() == [
        "apple pie (8 servings, 1 ingredients)",
        "Omelette (1 servings, 1 ingredients)",
        "Pancakes (2 servings, 3 ingredients)",
    ]


def test_show_pancakes(pancakes, run):
    code, out, _ = run("show", "pancakes")
    assert code == 0
    assert out == "Pancakes (2 servings)\n- 200 g flour\n- 2 eggs\n- 300 ml milk\n"
    assert "Notes" not in out


def test_show_unknown(pancakes, run):
    code, out, err = run("show", "Unknown")
    assert code == 1
    assert out == ""
    assert err.strip() == "Error: recipe 'Unknown' not found"


# ---------------------------------------------------------------- F3 delete

def test_delete(pancakes, run):
    code, out, _ = run("delete", "pancakes")
    assert code == 0
    assert out == "Deleted recipe 'Pancakes'.\n"
    assert read_json(pancakes)["recipes"] == []
    assert run("list")[1] == "No recipes yet.\n"


def test_delete_missing(pancakes, run):
    before = pancakes.read_bytes()
    code, _, err = run("delete", "Waffles")
    assert code == 1
    assert err.strip() == "Error: recipe 'Waffles' not found"
    assert pancakes.read_bytes() == before


# ---------------------------------------------------------------- F4 scale

def test_scale_up(pancakes, run):
    code, out, _ = run("scale", "pancakes", "3")
    assert code == 0
    assert out == ("Pancakes (scaled from 2 to 3 servings)\n"
                   "- 300 g flour\n- 3 eggs\n- 450 ml milk\n")


def test_scale_down(pancakes, run):
    _, out, _ = run("scale", "pancakes", "1")
    assert out.splitlines()[1:] == ["- 100 g flour", "- 1 eggs", "- 150 ml milk"]


def test_scale_thirds(db, run):
    run("add", "Tea", "--servings", "3", "--ingredient", "1 cup milk")
    code, out, _ = run("scale", "tea", "1")
    assert code == 0
    assert "- 0.33 cup milk" in out.splitlines()


@pytest.mark.parametrize("people", ["0", "-1", "1.5", "x"])
def test_scale_bad_people(pancakes, run, people):
    code, out, err = run("scale", "pancakes", people)
    assert code == 1
    assert out == ""
    assert err.startswith("Error: ")


def test_scale_unknown(pancakes, run):
    code, _, err = run("scale", "Waffles", "2")
    assert code == 1
    assert err.strip() == "Error: recipe 'Waffles' not found"


def test_scale_does_not_change_stored(pancakes, run):
    before = pancakes.read_bytes()
    run("scale", "pancakes", "7")
    assert pancakes.read_bytes() == before


# ---------------------------------------------------------------- F5 shop

def test_shop_basic(omelette, run):
    code, out, _ = run("shop", "Pancakes", "Omelette")
    assert code == 0
    assert out == ("Shopping list (2 recipes)\n- 15 ml butter\n- 5 eggs\n"
                   "- 200 g flour\n- 350 ml milk\n")


def test_shop_scaled(omelette, run):
    code, out, _ = run("shop", "Pancakes:4", "Omelette")
    assert code == 0
    assert out.splitlines() == ["Shopping list (2 recipes)", "- 15 ml butter", "- 7 eggs",
                                "- 400 g flour", "- 650 ml milk"]


def test_shop_kg(db, run):
    run("add", "A", "--servings", "1", "--ingredient", "800 g flour")
    run("add", "B", "--servings", "1", "--ingredient", "0.5 kg flour")
    _, out, _ = run("shop", "A", "B")
    assert out.splitlines()[1:] == ["- 1.3 kg flour"]


def test_shop_separate_families(db, run):
    run("add", "A", "--servings", "1", "--ingredient", "200 g sugar")
    run("add", "B", "--servings", "1", "--ingredient", "1 cup sugar")
    _, out, _ = run("shop", "A", "B")
    assert out.splitlines()[1:] == ["- 200 g sugar", "- 240 ml sugar"]


def test_shop_unknown_prints_nothing(pancakes, run):
    code, out, err = run("shop", "Pancakes", "Waffles")
    assert code == 1
    assert out == ""
    assert err.strip() == "Error: recipe 'Waffles' not found"


@pytest.mark.parametrize("spec", ["Pancakes:0", "Pancakes:x"])
def test_shop_bad_people(pancakes, run, spec):
    code, out, err = run("shop", spec)
    assert code == 1
    assert out == ""
    assert err.startswith("Error: ")


def test_shop_same_recipe_twice(pancakes, run):
    _, out, _ = run("shop", "Pancakes", "pancakes")
    assert out.splitlines() == ["Shopping list (2 recipes)", "- 4 eggs", "- 400 g flour",
                                "- 600 ml milk"]


# ---------------------------------------------------------------- F6 storage file

def test_file_option(tmp_path, monkeypatch, run):
    monkeypatch.delenv("RECIPEBOX_FILE", raising=False)
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "sub" / "a.json"
    code, _, _ = run("--file", str(target), *PANCAKES_ADD)
    assert code == 0
    assert target.exists()
    assert not (tmp_path / "recipes.json").exists()


def test_env_var(tmp_path, monkeypatch, run):
    monkeypatch.chdir(tmp_path)
    env_file = tmp_path / "b.json"
    monkeypatch.setenv("RECIPEBOX_FILE", str(env_file))
    run(*PANCAKES_ADD)
    assert env_file.exists()
    _, out, _ = run("list")
    assert out.startswith("Pancakes")


def test_file_option_wins_over_env(tmp_path, monkeypatch, run):
    monkeypatch.chdir(tmp_path)
    env_file = tmp_path / "env.json"
    cli_file = tmp_path / "cli.json"
    monkeypatch.setenv("RECIPEBOX_FILE", str(env_file))
    run("--file", str(cli_file), *PANCAKES_ADD)
    assert cli_file.exists() and not env_file.exists()
    assert run("list")[1] == "No recipes yet.\n"
    assert run("--file", str(cli_file), "list")[1].startswith("Pancakes")


def test_default_file_in_cwd(tmp_path, monkeypatch, run):
    monkeypatch.delenv("RECIPEBOX_FILE", raising=False)
    monkeypatch.chdir(tmp_path)
    run(*PANCAKES_ADD)
    assert (tmp_path / "recipes.json").exists()


def test_list_missing_file_not_created(db, run):
    assert run("list")[1] == "No recipes yet.\n"
    assert not db.exists()


@pytest.mark.parametrize("argv", [["list"], ["show", "x"], ["delete", "x"], ["scale", "x", "2"],
                                  ["shop", "x"], PANCAKES_ADD])
def test_invalid_json_file(db, run, argv):
    db.write_text("{oops", encoding="utf-8")
    code, out, err = run(*argv)
    assert code == 1
    assert err.strip() == f"Error: could not read {db}: invalid JSON"
    assert db.read_text(encoding="utf-8") == "{oops"


# ---------------------------------------------------------------- entry point

def test_python_dash_m(tmp_path):
    path = tmp_path / "m.json"
    res = subprocess.run([sys.executable, "-m", "recipebox", "--file", str(path), "list"],
                         capture_output=True, text=True, timeout=60)
    assert res.returncode == 0
    assert res.stdout.strip() == "No recipes yet."
