"""Tests for units.py (Assumptions 9, 10, 12)."""

import pytest

from recipebox.units import format_quantity, normalize_unit, pretty, to_base, unit_family


@pytest.mark.parametrize("text,expected", [
    ("g", "g"), ("G", "g"), ("kg", "kg"), ("ml", "ml"), ("l", "l"), ("L", "l"),
    ("tsp", "tsp"), ("tbsp", "tbsp"), ("cup", "cup"), ("", ""), ("pcs", ""),
    ("gram", "g"), ("grams", "g"), ("kilogram", "kg"), ("kilograms", "kg"),
    ("liter", "l"), ("liters", "l"), ("litre", "l"), ("litres", "l"),
    ("teaspoon", "tsp"), ("teaspoons", "tsp"), ("tablespoon", "tbsp"),
    ("tablespoons", "tbsp"), ("cups", "cup"), ("Cups", "cup"),
    ("pc", ""), ("piece", ""), ("pieces", ""),
])
def test_normalize_unit_known(text, expected):
    assert normalize_unit(text) == expected


@pytest.mark.parametrize("text", ["pinch", "oz", "lb", "dash", "flour", "fl oz"])
def test_normalize_unit_unknown(text):
    assert normalize_unit(text) is None


@pytest.mark.parametrize("unit,family", [
    ("g", "mass"), ("kg", "mass"), ("ml", "volume"), ("l", "volume"),
    ("tsp", "volume"), ("tbsp", "volume"), ("cup", "volume"), ("", "count"), ("pcs", "count"),
])
def test_unit_family(unit, family):
    assert unit_family(unit) == family


def test_unit_family_unknown_raises():
    with pytest.raises(ValueError):
        unit_family("pinch")


@pytest.mark.parametrize("qty,unit,expected", [
    (1.5, "kg", (1500.0, "g")), (200, "g", (200.0, "g")), (0.5, "l", (500.0, "ml")),
    (1, "tsp", (5.0, "ml")), (1, "tbsp", (15.0, "ml")), (1, "cup", (240.0, "ml")),
    (3, "", (3.0, "")),
])
def test_to_base(qty, unit, expected):
    assert to_base(qty, unit) == expected


@pytest.mark.parametrize("qty,base,expected", [
    (1300, "g", (1.3, "kg")), (1000, "g", (1.0, "kg")), (999, "g", (999.0, "g")),
    (1500, "ml", (1.5, "l")), (350, "ml", (350.0, "ml")), (5000, "", (5000.0, "")),
])
def test_pretty(qty, base, expected):
    assert pretty(qty, base) == expected


@pytest.mark.parametrize("q,expected", [
    (2.0, "2"), (0.50, "0.5"), (0.3333, "0.33"), (2, "2"), (1.3, "1.3"),
    (100.0, "100"), (0.006, "0.01"),
    (1234567.891, "1234567.89"), (0.001, "0"),
])
def test_format_quantity(q, expected):
    assert format_quantity(q) == expected
