"""Data models for RecipeBox."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Ingredient:
    """One ingredient line: a quantity of something, with an optional unit."""

    name: str
    quantity: float
    unit: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-ready dict."""
        quantity: float | int = self.quantity
        if isinstance(quantity, float) and quantity.is_integer():
            quantity = int(quantity)
        return {"name": self.name, "quantity": quantity, "unit": self.unit}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Ingredient":
        """Build an Ingredient from a dict (as stored in JSON)."""
        if not isinstance(d, dict):
            raise ValueError("ingredient must be an object")
        name = d.get("name")
        quantity = d.get("quantity")
        unit = d.get("unit", "")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("ingredient name must be a non-empty string")
        if isinstance(quantity, bool) or not isinstance(quantity, (int, float)):
            raise ValueError(f"ingredient '{name}' has an invalid quantity")
        if not math.isfinite(quantity) or quantity <= 0:
            raise ValueError(
                f"ingredient '{name}' quantity must be a finite number greater than 0"
            )
        if not isinstance(unit, str):
            raise ValueError(f"ingredient '{name}' has an invalid unit")
        return cls(name=name, quantity=float(quantity), unit=unit)


@dataclass
class Recipe:
    """A recipe: name, number of servings, ingredients and free-text notes."""

    name: str
    servings: int
    ingredients: list[Ingredient] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-ready dict."""
        return {
            "name": self.name,
            "servings": self.servings,
            "ingredients": [i.to_dict() for i in self.ingredients],
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Recipe":
        """Build a Recipe from a dict (as stored in JSON)."""
        if not isinstance(d, dict):
            raise ValueError("recipe must be an object")
        name = d.get("name")
        servings = d.get("servings")
        ingredients = d.get("ingredients", [])
        notes = d.get("notes", "")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("recipe name must be a non-empty string")
        if isinstance(servings, bool) or not isinstance(servings, int):
            raise ValueError(f"recipe '{name}' has invalid servings")
        if servings < 1:
            raise ValueError(f"recipe '{name}' servings must be at least 1")
        if not isinstance(ingredients, list):
            raise ValueError(f"recipe '{name}' has an invalid ingredient list")
        if not isinstance(notes, str):
            raise ValueError(f"recipe '{name}' has invalid notes")
        return cls(
            name=name,
            servings=servings,
            ingredients=[Ingredient.from_dict(i) for i in ingredients],
            notes=notes,
        )
