"""Core RecipeBox logic: parsing, recipe operations, scaling and shopping lists.

Everything here is pure (no file or console I/O) so both the CLI and a web
page can use it.
"""

from __future__ import annotations

import math
import re
from dataclasses import replace

from .models import Ingredient, Recipe
from .units import FAMILY_ORDER, format_quantity, normalize_unit, pretty, to_base, unit_family

_INT_RE = re.compile(r"^\d+$")
_DEC_RE = re.compile(r"^(\d+\.\d*|\.\d+)$")
_FRAC_RE = re.compile(r"^(\d+)/(\d+)$")
_MIXED_RE = re.compile(r"^(\d+)\s+(\d+)/(\d+)$")


# ---------------------------------------------------------------- parsing

def _fraction(num: str, den: str, original: str) -> float:
    """Return num/den, rejecting a zero denominator."""
    if int(den) == 0:
        raise ValueError(f"invalid quantity '{original}': division by zero")
    return int(num) / int(den)


def parse_quantity(text: str) -> float:
    """Parse an integer, decimal, fraction ``a/b`` or mixed number ``a b/c``.

    Raises ValueError for anything else.
    """
    s = " ".join(text.split())
    if _INT_RE.match(s) or _DEC_RE.match(s):
        value = float(s)
    elif m := _FRAC_RE.match(s):
        value = _fraction(m.group(1), m.group(2), text)
    elif m := _MIXED_RE.match(s):
        value = int(m.group(1)) + _fraction(m.group(2), m.group(3), text)
    else:
        raise ValueError(f"invalid quantity '{text}'")
    if not math.isfinite(value):
        raise ValueError(f"invalid quantity '{text}'")
    return value


def parse_ingredient(text: str) -> Ingredient:
    """Parse ``"QTY [UNIT] NAME"`` (e.g. ``"1 1/2 cups milk"``) into an Ingredient.

    Raises ValueError with a clear message on bad input.
    """
    tokens = text.split()
    if not tokens:
        raise ValueError("ingredient text is empty")

    # Quantity: either a mixed number (two tokens) or a single token.
    if len(tokens) >= 2 and _INT_RE.match(tokens[0]) and _FRAC_RE.match(tokens[1]):
        qty_text = f"{tokens[0]} {tokens[1]}"
        rest = tokens[2:]
    else:
        qty_text = tokens[0]
        rest = tokens[1:]
    try:
        quantity = parse_quantity(qty_text)
    except ValueError:
        raise ValueError(f"invalid quantity '{qty_text}' in '{text.strip()}'") from None
    if quantity <= 0:
        raise ValueError(f"quantity must be greater than 0 in '{text.strip()}'")

    unit = ""
    if rest:
        candidate = normalize_unit(rest[0])
        if candidate is not None:
            unit = candidate
            rest = rest[1:]

    name = " ".join(rest).strip().lower()
    if not name:
        raise ValueError(f"missing ingredient name in '{text.strip()}'")
    return Ingredient(name=name, quantity=quantity, unit=unit)


def format_ingredient(ing: Ingredient) -> str:
    """Return ``"<qty> <unit> <name>"`` or ``"<qty> <name>"`` when unit is empty."""
    qty = format_quantity(ing.quantity)
    if ing.unit:
        return f"{qty} {ing.unit} {ing.name}"
    return f"{qty} {ing.name}"


# ---------------------------------------------------------------- recipes

def _key(name: str) -> str:
    """Normalize a recipe name for case-insensitive lookups."""
    return name.strip().casefold()


def find_recipe(recipes: list[Recipe], name: str) -> Recipe | None:
    """Return the recipe whose name matches (case-insensitive, trimmed), or None."""
    key = _key(name)
    for recipe in recipes:
        if _key(recipe.name) == key:
            return recipe
    return None


def _validate_servings(value: object, what: str = "servings") -> int:
    """Return ``value`` if it is an int >= 1, otherwise raise ValueError."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{what} must be a whole number of at least 1 (got {value!r})")
    return value


def validate_recipe(recipe: Recipe) -> None:
    """Raise ValueError if the recipe has an empty name, bad servings or bad quantities."""
    if not recipe.name or not recipe.name.strip():
        raise ValueError("recipe name must not be empty")
    _validate_servings(recipe.servings)
    if not recipe.ingredients:
        raise ValueError("a recipe needs at least one ingredient")
    for ing in recipe.ingredients:
        if not ing.name or not ing.name.strip():
            raise ValueError("ingredient name must not be empty")
        if not isinstance(ing.quantity, (int, float)) or isinstance(ing.quantity, bool):
            raise ValueError(f"invalid quantity for '{ing.name}'")
        if not math.isfinite(ing.quantity) or ing.quantity <= 0:
            raise ValueError(f"quantity for '{ing.name}' must be greater than 0")
        if normalize_unit(ing.unit) is None:
            raise ValueError(f"unknown unit '{ing.unit}' for '{ing.name}'")


def add_recipe(recipes: list[Recipe], recipe: Recipe) -> list[Recipe]:
    """Return a new list with ``recipe`` added.

    Raises ValueError on a duplicate name (case-insensitive) or invalid data.
    """
    validate_recipe(recipe)
    if find_recipe(recipes, recipe.name) is not None:
        raise ValueError(f"recipe '{recipe.name.strip()}' already exists")
    stored = replace(recipe, name=recipe.name.strip())
    return [*recipes, stored]


def delete_recipe(recipes: list[Recipe], name: str) -> tuple[list[Recipe], Recipe]:
    """Return (new list without the recipe, the removed recipe).

    Raises KeyError if no recipe matches ``name``.
    """
    target = find_recipe(recipes, name)
    if target is None:
        raise KeyError(f"recipe '{name}' not found")
    remaining = [r for r in recipes if r is not target]
    return remaining, target


def scale_recipe(recipe: Recipe, people: int) -> Recipe:
    """Return a new Recipe scaled to ``people`` servings (units unchanged).

    Raises ValueError if ``people`` is not an integer >= 1.
    """
    _validate_servings(people, "people")
    factor = people / recipe.servings
    ingredients = [
        Ingredient(name=i.name, quantity=i.quantity * factor, unit=i.unit)
        for i in recipe.ingredients
    ]
    return Recipe(name=recipe.name, servings=people, ingredients=ingredients, notes=recipe.notes)


# ---------------------------------------------------------------- shopping

def parse_people(text: str) -> int:
    """Parse a people/servings count; raises ValueError unless it is an integer >= 1."""
    s = text.strip()
    if not _INT_RE.match(s) or int(s) < 1:
        raise ValueError(f"people must be a whole number of at least 1 (got '{text}')")
    return int(s)


def parse_shop_spec(text: str) -> tuple[str, int | None]:
    """Parse ``NAME`` or ``NAME:PEOPLE`` into (name, people or None).

    Raises ValueError for an empty name or a bad PEOPLE value.
    """
    if ":" in text:
        name, _, people_text = text.rpartition(":")
        people: int | None = parse_people(people_text)
    else:
        name, people = text, None
    name = name.strip()
    if not name:
        raise ValueError(f"missing recipe name in '{text}'")
    return name, people


def shopping_list(items: list[tuple[Recipe, int | None]]) -> list[Ingredient]:
    """Combine ingredients of several (recipe, people) pairs into one list.

    ``people`` None means "use the recipe's own servings". Items are grouped by
    (ingredient name, unit family), summed in the base unit, shown in a nice
    unit and sorted by name, then family (count, mass, volume).
    """
    totals: dict[tuple[str, str], tuple[float, str]] = {}
    for recipe, people in items:
        scaled = recipe if people is None else scale_recipe(recipe, people)
        for ing in scaled.ingredients:
            family = unit_family(ing.unit)
            amount, base = to_base(ing.quantity, ing.unit)
            key = (ing.name, family)
            previous = totals.get(key, (0.0, base))[0]
            totals[key] = (previous + amount, base)

    result: list[Ingredient] = []
    for (name, family) in sorted(totals, key=lambda k: (k[0], FAMILY_ORDER[k[1]])):
        amount, base = totals[(name, family)]
        qty, unit = pretty(amount, base)
        result.append(Ingredient(name=name, quantity=qty, unit=unit))
    return result
