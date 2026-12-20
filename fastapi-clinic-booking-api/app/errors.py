"""Typed booking errors. The API layer maps each type to an HTTP status."""


class BookingError(Exception):
    """Base class; `code` is a stable machine-readable identifier."""

    code = "booking_error"
    http_status = 400


class ValidationError(BookingError):
    code = "validation_error"
    http_status = 422


class NotFoundError(BookingError):
    code = "not_found"
    http_status = 404


class ConflictError(BookingError):
    code = "conflict"
    http_status = 409
