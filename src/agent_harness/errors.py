"""Explicit refusals at backend boundaries."""


class BackendError(Exception):
    """Base class for backend failures."""


class InvalidRequest(BackendError, ValueError):
    """Malformed or unsupported boundary input."""


class CapacityExceeded(BackendError):
    """Admission would exceed a declared resource budget."""


class IntegrityError(BackendError):
    """Observed bytes do not match their immutable commitment."""
