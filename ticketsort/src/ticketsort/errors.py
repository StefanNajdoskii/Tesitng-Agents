"""Shared error type. Kept in its own module so storage.py and core.py can both use it."""


class TicketSortError(ValueError):
    """A user-facing error (bad input, duplicate, unknown movie, bad store file)."""
