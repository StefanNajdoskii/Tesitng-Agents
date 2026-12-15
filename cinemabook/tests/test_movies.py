"""Feature 1: movies (core)."""

import pytest

from cinemabook import core
from cinemabook.errors import ValidationError


def test_add_and_list_movies(db):
    """1.6 core return shapes."""
    assert core.add_movie(db, "Dune") == {"id": 1, "title": "Dune"}
    assert core.add_movie(db, "  Alien  ") == {"id": 2, "title": "Alien"}
    assert core.list_movies(db) == [{"id": 1, "title": "Dune"}, {"id": 2, "title": "Alien"}]


def test_list_movies_empty(db):
    assert core.list_movies(db) == []


def test_duplicate_title_case_insensitive(db):
    core.add_movie(db, "Dune")
    with pytest.raises(ValidationError, match="already exists"):
        core.add_movie(db, "dune")
    with pytest.raises(ValidationError, match="already exists"):
        core.add_movie(db, " DUNE ")


@pytest.mark.parametrize("title", ["", "   ", "x" * 101, None, 123])
def test_invalid_titles(db, title):
    with pytest.raises(ValidationError):
        core.add_movie(db, title)


def test_title_length_boundary(db):
    assert core.add_movie(db, "x" * 100)["title"] == "x" * 100


def test_unicode_title(db):
    assert core.add_movie(db, "Amélie – 東京")["title"] == "Amélie – 東京"
