"""Money helpers. All amounts are integer cents; no floats are used."""

import re

from cinemabook.errors import ValidationError

_MONEY_RE = re.compile(r"^\d{1,4}(\.\d{1,2})?$", re.ASCII)


def parse_money(text: str) -> int:
    """Parse a decimal string like '10', '9.5' or '12.50' into integer cents.

    Allowed range is 0 to 9999.99 with at most two decimals.
    Raises ValidationError for anything else.
    """
    value = str(text).strip()
    if not _MONEY_RE.fullmatch(value):
        raise ValidationError(
            f"Invalid price '{text}': use a number from 0 to 9999.99 with at most 2 decimals"
        )
    whole, _, frac = value.partition(".")
    return int(whole) * 100 + int(frac.ljust(2, "0") or "0")


def format_money(cents: int) -> str:
    """Format integer cents as a string with two decimals, e.g. 2400 -> '24.00'."""
    sign = "-" if cents < 0 else ""
    cents = abs(int(cents))
    return f"{sign}{cents // 100}.{cents % 100:02d}"
