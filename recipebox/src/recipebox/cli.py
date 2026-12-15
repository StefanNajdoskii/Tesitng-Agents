"""Command-line interface for RecipeBox.

The CLI only parses arguments, calls functions from ``core`` and ``storage``
and prints results. Errors go to stderr with exit code 1.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from . import __version__
from .core import (
    add_recipe,
    delete_recipe,
    find_recipe,
    format_ingredient,
    parse_ingredient,
    parse_people,
    parse_shop_spec,
    scale_recipe,
    shopping_list,
)
from .models import Recipe
from .storage import StorageError, load_recipes, resolve_path, save_recipes


class UserError(Exception):
    """A problem caused by user input; printed as ``Error: <message>``."""


def _not_found(name: str) -> UserError:
    return UserError(f"recipe '{name}' not found")


def _get_recipe(recipes: list[Recipe], name: str) -> Recipe:
    recipe = find_recipe(recipes, name)
    if recipe is None:
        raise _not_found(name)
    return recipe


# ---------------------------------------------------------------- commands

def cmd_add(args: argparse.Namespace, path: Path) -> int:
    """Add a new recipe."""
    if not args.ingredient:
        raise UserError("at least one --ingredient is required")
    try:
        servings = parse_people(args.servings)
    except ValueError:
        raise UserError(
            f"servings must be a whole number of at least 1 (got '{args.servings}')"
        ) from None
    ingredients = [parse_ingredient(text) for text in args.ingredient]
    recipe = Recipe(name=args.name, servings=servings, ingredients=ingredients,
                    notes=args.notes or "")
    recipes = load_recipes(path)
    recipes = add_recipe(recipes, recipe)
    save_recipes(path, recipes)
    stored = recipes[-1]
    print(f"Added recipe '{stored.name}' ({stored.servings} servings, "
          f"{len(stored.ingredients)} ingredients).")
    return 0


def cmd_list(args: argparse.Namespace, path: Path) -> int:
    """List all recipes sorted by name."""
    recipes = load_recipes(path)
    if not recipes:
        print("No recipes yet.")
        return 0
    for r in sorted(recipes, key=lambda r: r.name.casefold()):
        print(f"{r.name} ({r.servings} servings, {len(r.ingredients)} ingredients)")
    return 0


def cmd_show(args: argparse.Namespace, path: Path) -> int:
    """Show one recipe."""
    recipe = _get_recipe(load_recipes(path), args.name)
    print(f"{recipe.name} ({recipe.servings} servings)")
    for ing in recipe.ingredients:
        print(f"- {format_ingredient(ing)}")
    if recipe.notes:
        print(f"Notes: {recipe.notes}")
    return 0


def cmd_delete(args: argparse.Namespace, path: Path) -> int:
    """Delete one recipe."""
    recipes = load_recipes(path)
    try:
        remaining, removed = delete_recipe(recipes, args.name)
    except KeyError:
        raise _not_found(args.name) from None
    save_recipes(path, remaining)
    print(f"Deleted recipe '{removed.name}'.")
    return 0


def cmd_scale(args: argparse.Namespace, path: Path) -> int:
    """Show a recipe scaled to a number of people."""
    people = parse_people(args.people)
    recipe = _get_recipe(load_recipes(path), args.name)
    scaled = scale_recipe(recipe, people)
    print(f"{recipe.name} (scaled from {recipe.servings} to {people} servings)")
    for ing in scaled.ingredients:
        print(f"- {format_ingredient(ing)}")
    return 0


def cmd_shop(args: argparse.Namespace, path: Path) -> int:
    """Print a combined shopping list for several recipes."""
    specs = [parse_shop_spec(text) for text in args.specs]
    recipes = load_recipes(path)
    items = [(_get_recipe(recipes, name), people) for name, people in specs]
    lines = shopping_list(items)
    print(f"Shopping list ({len(items)} recipes)")
    for ing in lines:
        print(f"- {format_ingredient(ing)}")
    return 0


def cmd_web(args: argparse.Namespace, path: Path) -> int:
    """Start the local web page (blocks until Ctrl+C)."""
    from . import web  # imported lazily so other commands stay fast

    port = web.DEFAULT_PORT if args.port is None else args.port
    if not 0 <= port <= 65535:
        raise UserError(f"port must be between 0 and 65535 (got {port})")
    try:
        return web.run(path, port=port, open_browser=not args.no_browser)
    except OSError as exc:
        raise UserError(f"could not start the web server on port {port}: {exc}") from None


# ---------------------------------------------------------------- parser

Handler = Callable[[argparse.Namespace, Path], int]


def add_subcommands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register all subcommands. Extend this function to add new commands (e.g. ``web``)."""
    p = sub.add_parser("add", help="add a recipe")
    p.add_argument("name", help="recipe name")
    p.add_argument("--servings", required=True, help="number of servings (>= 1)")
    p.add_argument("--ingredient", action="append", default=[], metavar="TEXT",
                   help='ingredient as "QTY [UNIT] NAME", e.g. "200 g flour" (repeatable)')
    p.add_argument("--notes", default="", help="free-text notes")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("list", help="list all recipes")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="show one recipe")
    p.add_argument("name", help="recipe name")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("delete", help="delete a recipe")
    p.add_argument("name", help="recipe name")
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("scale", help="scale a recipe to a number of people")
    p.add_argument("name", help="recipe name")
    p.add_argument("people", help="number of people (>= 1)")
    p.set_defaults(func=cmd_scale)

    p = sub.add_parser("shop", help="combined shopping list")
    p.add_argument("specs", nargs="+", metavar="SPEC",
                   help="NAME or NAME:PEOPLE")
    p.set_defaults(func=cmd_shop)

    p = sub.add_parser("web", help="start the local web page")
    p.add_argument("--port", type=int, default=None,
                   help="port to listen on (default: 8770)")
    p.add_argument("--no-browser", action="store_true",
                   help="do not open the browser automatically")
    p.set_defaults(func=cmd_web)


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog="recipebox",
        description="Save recipes, scale them and build combined shopping lists.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--file", metavar="PATH", default=None,
                        help="recipe JSON file (default: $RECIPEBOX_FILE or ./recipes.json)")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True
    add_subcommands(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return an exit code (0 success, 1 user error)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    path = resolve_path(args.file)
    handler: Handler = args.func
    try:
        return handler(args, path)
    except (UserError, ValueError, StorageError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
