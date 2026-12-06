"""Shared error types and small formatting helpers."""

from __future__ import annotations


class AssetkitError(Exception):
    """A user-facing failure: printed as ``assetkit: <message>`` on stderr."""

    exit_code = 1


class CatalogError(AssetkitError):
    pass


class UnknownPackError(AssetkitError):
    def __init__(self, query: str, candidates: list[str] | None = None):
        message = f"unknown pack {query!r}"
        if candidates:
            message += "; did you mean: " + ", ".join(candidates[:5]) + "?"
        message += " (run `assetkit packs` to list packs)"
        super().__init__(message)


class NoMatchError(AssetkitError):
    pass


class FetchError(AssetkitError):
    pass


class InspectError(AssetkitError):
    pass


def human_bytes(n: int) -> str:
    """Format a byte count for terminal output (1.4 MB, 812 B)."""
    if n < 1000:
        return f"{n} B"
    units = ["KB", "MB", "GB", "TB"]
    value = float(n)
    for unit in units:
        value /= 1000.0
        if value < 1000 or unit == units[-1]:
            return f"{value:.1f} {unit}"
    return f"{n} B"


def human_duration(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    if seconds < 60:
        return f"{seconds:.2f} s"
    minutes, rest = divmod(seconds, 60)
    return f"{int(minutes)}m {rest:04.1f}s"
