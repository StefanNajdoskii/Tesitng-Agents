"""Tests for storage.py (F6, Assumptions 3-5)."""

import json
from pathlib import Path

import pytest

from recipebox.models import Ingredient, Recipe
from recipebox.storage import StorageError, load_recipes, resolve_path, save_recipes


def sample() -> list[Recipe]:
    return [
        Recipe("Pancakes", 2, [Ingredient("flour", 200, "g"), Ingredient("eggs", 2, ""),
                               Ingredient("milk", 0.5, "l")], notes="Mix well"),
        Recipe("Crème brûlée", 4, [Ingredient("sugar", 1.5, "tbsp")]),
    ]


def test_resolve_path_cli_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPEBOX_FILE", str(tmp_path / "env.json"))
    assert resolve_path(str(tmp_path / "cli.json")) == tmp_path / "cli.json"


def test_resolve_path_env(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPEBOX_FILE", str(tmp_path / "env.json"))
    assert resolve_path(None) == tmp_path / "env.json"


def test_resolve_path_default(monkeypatch, tmp_path):
    monkeypatch.delenv("RECIPEBOX_FILE", raising=False)
    monkeypatch.chdir(tmp_path)
    assert resolve_path(None).resolve() == (tmp_path / "recipes.json").resolve()


def test_load_missing_file_is_empty(tmp_path):
    path = tmp_path / "nope.json"
    assert load_recipes(path) == []
    assert not path.exists()


def test_round_trip(tmp_path):
    path = tmp_path / "r.json"
    recipes = sample()
    save_recipes(path, recipes)
    assert load_recipes(path) == recipes


def test_save_creates_parent_folders(tmp_path):
    path = tmp_path / "a" / "b" / "r.json"
    save_recipes(path, sample())
    assert path.exists()


def test_saved_json_format(tmp_path):
    path = tmp_path / "r.json"
    save_recipes(path, sample())
    text = path.read_text(encoding="utf-8")
    assert "Crème brûlée" in text  # ensure_ascii=False
    assert '\n  "recipes"' in text  # indent=2
    data = json.loads(text)
    assert data["version"] == 1
    p = data["recipes"][0]
    assert set(p) == {"name", "servings", "ingredients", "notes"}
    assert p["ingredients"][0] == {"name": "flour", "quantity": 200, "unit": "g"}
    assert p["ingredients"][1] == {"name": "eggs", "quantity": 2, "unit": ""}


def test_save_leaves_no_temp_files(tmp_path):
    path = tmp_path / "r.json"
    save_recipes(path, sample())
    save_recipes(path, sample()[:1])
    assert [p.name for p in tmp_path.iterdir()] == ["r.json"]


def test_save_empty_list(tmp_path):
    path = tmp_path / "r.json"
    save_recipes(path, [])
    assert load_recipes(path) == []


@pytest.mark.parametrize("content", ["{not json", "", "[1, 2"])
def test_load_invalid_json(tmp_path, content):
    path = tmp_path / "bad.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(StorageError, match="invalid JSON"):
        load_recipes(path)
    assert path.read_text(encoding="utf-8") == content


@pytest.mark.parametrize("data", [
    [], {"recipes": "x"}, {"version": 1},
    {"recipes": [{"name": "x"}]},
    {"recipes": [{"name": "x", "servings": "2", "ingredients": []}]},
    {"recipes": [{"name": "x", "servings": 2, "ingredients": [{"name": "a", "quantity": "1"}]}]},
])
def test_load_bad_structure(tmp_path, data):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(StorageError):
        load_recipes(path)


def test_models_to_from_dict():
    r = sample()[0]
    assert Recipe.from_dict(r.to_dict()) == r
    i = Ingredient("eggs", 2.0)
    assert i.unit == ""
    assert Ingredient.from_dict(i.to_dict()) == i


# ------------------------------------------- review MUST FIX 2: invalid values

BAD_VALUE_FILES = {
    "servings_0": '{"version": 1, "recipes": [{"name": "Z", "servings": 0, '
                  '"ingredients": [{"name": "flour", "quantity": 100, "unit": "g"}]}]}',
    "servings_-1": '{"version": 1, "recipes": [{"name": "Z", "servings": -1, '
                   '"ingredients": [{"name": "flour", "quantity": 100, "unit": "g"}]}]}',
    "quantity_0": '{"version": 1, "recipes": [{"name": "Z", "servings": 2, '
                  '"ingredients": [{"name": "flour", "quantity": 0, "unit": "g"}]}]}',
    "quantity_-5": '{"version": 1, "recipes": [{"name": "Z", "servings": 2, '
                   '"ingredients": [{"name": "flour", "quantity": -5, "unit": "g"}]}]}',
    "quantity_NaN": '{"version": 1, "recipes": [{"name": "Z", "servings": 2, '
                    '"ingredients": [{"name": "flour", "quantity": NaN, "unit": "g"}]}]}',
    "quantity_Infinity": '{"version": 1, "recipes": [{"name": "Z", "servings": 2, '
                         '"ingredients": [{"name": "flour", "quantity": Infinity, "unit": "g"}]}]}',
}


@pytest.mark.parametrize("case", sorted(BAD_VALUE_FILES))
def test_load_rejects_invalid_values(tmp_path, case):
    path = tmp_path / "bad.json"
    path.write_text(BAD_VALUE_FILES[case], encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(StorageError, match=r"could not read .*invalid format \("):
        load_recipes(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize("case", sorted(BAD_VALUE_FILES))
@pytest.mark.parametrize("argv", [["list"], ["show", "Z"], ["scale", "Z", "2"], ["shop", "Z:2"]])
def test_cli_invalid_values_exit_1(tmp_path, capsys, case, argv):
    from recipebox import cli

    path = tmp_path / "bad.json"
    path.write_text(BAD_VALUE_FILES[case], encoding="utf-8")
    before = path.read_bytes()
    code = cli.main(["--file", str(path), *argv])
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err.startswith("Error: could not read ")
    assert "invalid format" in err
    assert "Traceback" not in err
    assert path.read_bytes() == before


def test_models_reject_servings_and_quantity_directly():
    good = {"name": "flour", "quantity": 1, "unit": "g"}
    for servings in (0, -1):
        with pytest.raises(ValueError):
            Recipe.from_dict({"name": "x", "servings": servings, "ingredients": [good]})
    for q in (0, -0.5, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            Ingredient.from_dict({"name": "flour", "quantity": q, "unit": "g"})
    # boundary values that must still be accepted
    assert Recipe.from_dict({"name": "x", "servings": 1, "ingredients": [good]}).servings == 1
    assert Ingredient.from_dict({"name": "salt", "quantity": 0.001, "unit": "g"}).quantity == 0.001
