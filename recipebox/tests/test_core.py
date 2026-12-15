"""Tests for core.py: parsing, recipe ops, scaling, shopping list."""

import pytest

from recipebox.core import (
    add_recipe, delete_recipe, find_recipe, format_ingredient, parse_ingredient,
    parse_quantity, parse_shop_spec, scale_recipe, shopping_list,
)
from recipebox.models import Ingredient, Recipe


def pancakes() -> Recipe:
    return Recipe("Pancakes", 2, [Ingredient("flour", 200, "g"), Ingredient("eggs", 2, ""),
                                  Ingredient("milk", 300, "ml")])


def omelette() -> Recipe:
    return Recipe("Omelette", 1, [Ingredient("eggs", 3, ""), Ingredient("milk", 50, "ml"),
                                  Ingredient("butter", 1, "tbsp")])


def lines(items):
    return [format_ingredient(i) for i in shopping_list(items)]


# ---------------------------------------------------------------- parse_quantity

@pytest.mark.parametrize("text,expected", [
    ("2", 2.0), ("0.5", 0.5), ("1/2", 0.5), ("1 1/2", 1.5), ("3/4", 0.75), ("10", 10.0),
])
def test_parse_quantity_valid(text, expected):
    assert parse_quantity(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["abc", "", "1,5", "1/0", "-1", "1/2/3", "½", "1e5x", "nan", "inf"])
def test_parse_quantity_invalid(text):
    with pytest.raises(ValueError):
        parse_quantity(text)


# ---------------------------------------------------------------- parse_ingredient

@pytest.mark.parametrize("text,expected", [
    ("200 g flour", Ingredient("flour", 200, "g")),
    ("2 eggs", Ingredient("eggs", 2, "")),
    ("1/2 cup milk", Ingredient("milk", 0.5, "cup")),
    ("1 1/2 tbsp sugar", Ingredient("sugar", 1.5, "tbsp")),
    ("0.5 l water", Ingredient("water", 0.5, "l")),
    ("1 1/2 cups milk", Ingredient("milk", 1.5, "cup")),
    ("1 pinch salt", Ingredient("pinch salt", 1, "")),
    ("2 Grams Brown SUGAR", Ingredient("brown sugar", 2, "g")),
    ("3 pcs apples", Ingredient("apples", 3, "")),
    ("  200   g   Flour  ", Ingredient("flour", 200, "g")),
])
def test_parse_ingredient_valid(text, expected):
    assert parse_ingredient(text) == expected


def test_parse_ingredient_invalid_quantity_message():
    with pytest.raises(ValueError, match=r"invalid quantity 'abc' in 'abc flour'"):
        parse_ingredient("abc flour")


@pytest.mark.parametrize("text", ["200 g", "2", "", "   ", "0 g flour", "-1 g flour", "1/0 g flour"])
def test_parse_ingredient_invalid(text):
    with pytest.raises(ValueError):
        parse_ingredient(text)


def test_format_ingredient():
    assert format_ingredient(Ingredient("flour", 200.0, "g")) == "200 g flour"
    assert format_ingredient(Ingredient("eggs", 2.0, "")) == "2 eggs"
    assert format_ingredient(Ingredient("milk", 1 / 3, "cup")) == "0.33 cup milk"


# ---------------------------------------------------------------- recipe ops

def test_find_recipe_case_insensitive_and_trimmed():
    rs = [pancakes()]
    assert find_recipe(rs, "  pAnCaKeS ") is rs[0]
    assert find_recipe(rs, "waffles") is None
    assert find_recipe([], "x") is None


def test_add_recipe_returns_new_list():
    original: list[Recipe] = []
    new = add_recipe(original, pancakes())
    assert original == []
    assert [r.name for r in new] == ["Pancakes"]


def test_add_recipe_duplicate_case_insensitive():
    rs = add_recipe([], pancakes())
    dup = pancakes()
    dup.name = "pancakes"
    with pytest.raises(ValueError, match="already exists"):
        add_recipe(rs, dup)


@pytest.mark.parametrize("servings", [0, -1, 1.5, "2", True])
def test_add_recipe_bad_servings(servings):
    r = pancakes()
    r.servings = servings
    with pytest.raises(ValueError):
        add_recipe([], r)


@pytest.mark.parametrize("qty", [0, -5])
def test_add_recipe_bad_quantity(qty):
    r = Recipe("X", 1, [Ingredient("flour", qty, "g")])
    with pytest.raises(ValueError):
        add_recipe([], r)


def test_delete_recipe():
    rs = add_recipe(add_recipe([], pancakes()), omelette())
    remaining, removed = delete_recipe(rs, "PANCAKES")
    assert removed.name == "Pancakes"
    assert [r.name for r in remaining] == ["Omelette"]
    assert len(rs) == 2


def test_delete_recipe_missing():
    with pytest.raises(KeyError):
        delete_recipe([pancakes()], "waffles")


# ---------------------------------------------------------------- scaling (F4)

def test_scale_recipe_up():
    s = scale_recipe(pancakes(), 3)
    assert [format_ingredient(i) for i in s.ingredients] == ["300 g flour", "3 eggs", "450 ml milk"]
    assert s.servings == 3


def test_scale_recipe_down():
    s = scale_recipe(pancakes(), 1)
    assert [format_ingredient(i) for i in s.ingredients] == ["100 g flour", "1 eggs", "150 ml milk"]


def test_scale_recipe_thirds_keeps_unit():
    r = Recipe("Tea", 3, [Ingredient("milk", 1, "cup")])
    s = scale_recipe(r, 1)
    assert format_ingredient(s.ingredients[0]) == "0.33 cup milk"


def test_scale_recipe_does_not_change_original():
    r = pancakes()
    scale_recipe(r, 10)
    assert r == pancakes()


@pytest.mark.parametrize("people", [0, -2, 1.5])
def test_scale_recipe_bad_people(people):
    with pytest.raises(ValueError):
        scale_recipe(pancakes(), people)


def test_scale_recipe_big_value():
    s = scale_recipe(pancakes(), 1_000_000)
    assert format_ingredient(s.ingredients[0]) == "100000000 g flour"


# ---------------------------------------------------------------- shopping (F5)

@pytest.mark.parametrize("text,expected", [
    ("Pancakes", ("Pancakes", None)),
    ("Pancakes:4", ("Pancakes", 4)),
    (" Pancakes : 4 ", ("Pancakes", 4)),
])
def test_parse_shop_spec_valid(text, expected):
    assert parse_shop_spec(text) == expected


@pytest.mark.parametrize("text", ["Pancakes:0", "Pancakes:x", "Pancakes:", "Pancakes:-1",
                                  "Pancakes:1.5", ":3", ""])
def test_parse_shop_spec_invalid(text):
    with pytest.raises(ValueError):
        parse_shop_spec(text)


def test_shopping_list_basic():
    assert lines([(pancakes(), None), (omelette(), None)]) == [
        "15 ml butter", "5 eggs", "200 g flour", "350 ml milk"]


def test_shopping_list_scaled():
    assert lines([(pancakes(), 4), (omelette(), None)]) == [
        "15 ml butter", "7 eggs", "400 g flour", "650 ml milk"]


def test_shopping_list_kg_combination():
    a = Recipe("A", 1, [Ingredient("flour", 800, "g")])
    b = Recipe("B", 1, [Ingredient("flour", 0.5, "kg")])
    assert lines([(a, None), (b, None)]) == ["1.3 kg flour"]


def test_shopping_list_liter_combination():
    a = Recipe("A", 1, [Ingredient("milk", 4, "cup")])
    b = Recipe("B", 1, [Ingredient("milk", 0.5, "l")])
    assert lines([(a, None), (b, None)]) == ["1.46 l milk"]


def test_shopping_list_different_families_stay_separate():
    a = Recipe("A", 1, [Ingredient("sugar", 200, "g")])
    b = Recipe("B", 1, [Ingredient("sugar", 1, "cup")])
    assert lines([(a, None), (b, None)]) == ["200 g sugar", "240 ml sugar"]


def test_shopping_list_family_order_count_mass_volume():
    a = Recipe("A", 1, [Ingredient("x", 1, "cup"), Ingredient("x", 1, "g"), Ingredient("x", 2, "")])
    assert lines([(a, None)]) == ["2 x", "1 g x", "240 ml x"]


def test_shopping_list_same_recipe_twice():
    assert lines([(pancakes(), None), (pancakes(), None)]) == [
        "4 eggs", "400 g flour", "600 ml milk"]


def test_shopping_list_empty():
    assert shopping_list([]) == []


def test_shopping_list_does_not_modify_recipes():
    p = pancakes()
    shopping_list([(p, 4), (p, None)])
    assert p == pancakes()
