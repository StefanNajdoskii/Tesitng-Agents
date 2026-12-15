"""Tests for money.parse_money and money.format_money (cross-cutting criteria)."""

import pytest

from cinemabook.errors import CinemaError, ValidationError
from cinemabook.money import format_money, parse_money


@pytest.mark.parametrize(
    "text, cents",
    [("10", 1000), ("9.5", 950), ("0", 0), ("12.50", 1250), ("10.05", 1005),
     ("9999.99", 999999), (" 7 ", 700), ("0.01", 1)],
)
def test_parse_money_valid(text, cents):
    assert parse_money(text) == cents


@pytest.mark.parametrize(
    "text",
    ["1.234", "-1", "abc", "10000", "", "  ", "1.", ".5", "1,50", "1e3", "10.505",
     "١٠"],  # Arabic-Indic digits must not be accepted
)
def test_parse_money_invalid(text):
    with pytest.raises(ValidationError):
        parse_money(text)


def test_validation_error_is_cinema_and_value_error():
    assert issubclass(ValidationError, CinemaError)
    assert issubclass(CinemaError, ValueError)


@pytest.mark.parametrize(
    "cents, text",
    [(2400, "24.00"), (5, "0.05"), (0, "0.00"), (1250, "12.50"), (999999, "9999.99"),
     (123456789, "1234567.89")],
)
def test_format_money(cents, text):
    assert format_money(cents) == text


def test_parse_format_roundtrip():
    for text in ("0.00", "0.99", "10.50", "9999.99"):
        assert format_money(parse_money(text)) == text
