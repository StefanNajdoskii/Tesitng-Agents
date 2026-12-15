"""Exception classes for cinemabook."""


class CinemaError(ValueError):
    """Base class for all cinemabook errors."""


class ValidationError(CinemaError):
    """Raised when user input is invalid."""


class NotFoundError(CinemaError):
    """Raised when a movie, screening or booking does not exist."""


class SeatTakenError(CinemaError):
    """Raised when a requested seat is already booked."""
