"""Known units, unit families and conversions."""

from __future__ import annotations

# Canonical unit -> (family, factor to base unit)
_UNITS: dict[str, tuple[str, float]] = {
    "g": ("mass", 1.0),
    "kg": ("mass", 1000.0),
    "ml": ("volume", 1.0),
    "l": ("volume", 1000.0),
    "tsp": ("volume", 5.0),
    "tbsp": ("volume", 15.0),
    "cup": ("volume", 240.0),
    "": ("count", 1.0),
}

_BASE_UNITS: dict[str, str] = {"mass": "g", "volume": "ml", "count": ""}

_ALIASES: dict[str, str] = {
    "gram": "g",
    "grams": "g",
    "kilogram": "kg",
    "kilograms": "kg",
    "liter": "l",
    "liters": "l",
    "litre": "l",
    "litres": "l",
    "teaspoon": "tsp",
    "teaspoons": "tsp",
    "tablespoon": "tbsp",
    "tablespoons": "tbsp",
    "cups": "cup",
    "pc": "",
    "piece": "",
    "pieces": "",
    "pcs": "",
}

FAMILY_ORDER: dict[str, int] = {"count": 0, "mass": 1, "volume": 2}


def normalize_unit(text: str) -> str | None:
    """Return the canonical unit for ``text`` or ``None`` if it is not a known unit.

    The empty string is the count unit and is returned as ``""``.
    """
    key = text.strip().lower()
    if key in _ALIASES:
        return _ALIASES[key]
    if key in _UNITS:
        return key
    return None


def unit_family(unit: str) -> str:
    """Return ``"mass"``, ``"volume"`` or ``"count"`` for a (possibly aliased) unit."""
    canonical = normalize_unit(unit)
    if canonical is None:
        raise ValueError(f"unknown unit '{unit}'")
    return _UNITS[canonical][0]


def to_base(quantity: float, unit: str) -> tuple[float, str]:
    """Convert ``quantity`` in ``unit`` to its family's base unit (g, ml or "")."""
    canonical = normalize_unit(unit)
    if canonical is None:
        raise ValueError(f"unknown unit '{unit}'")
    family, factor = _UNITS[canonical]
    return float(quantity) * factor, _BASE_UNITS[family]


def pretty(quantity_in_base: float, base_unit: str) -> tuple[float, str]:
    """Pick a readable unit: >= 1000 g -> kg, >= 1000 ml -> l, otherwise unchanged."""
    if base_unit == "g" and quantity_in_base >= 1000:
        return quantity_in_base / 1000, "kg"
    if base_unit == "ml" and quantity_in_base >= 1000:
        return quantity_in_base / 1000, "l"
    return float(quantity_in_base), base_unit


def format_quantity(q: float) -> str:
    """Round to 2 decimals and strip trailing zeros: 2.0 -> "2", 0.3333 -> "0.33"."""
    text = f"{round(float(q), 2):.2f}".rstrip("0").rstrip(".")
    if text in ("-0", ""):
        return "0"
    return text
