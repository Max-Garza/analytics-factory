"""Which date the headcount pull is for, and where it writes."""

from datetime import date
from pathlib import Path


class DateOutOfRangeError(ValueError):
    """Raised when the data cannot say who was employed on a date."""


def pull_date(requested: date | None, first: date, last: date) -> date:
    """Choose the date to report.

    Args:
        requested: The date asked for, if any.
        first: First date of the data.
        last: Last date of the data.

    Returns:
        The requested date, or the last date of the data; never today.

    Raises:
        DateOutOfRangeError: If the requested date is outside the data.
    """
    if requested is None:
        return last
    if not first <= requested <= last:
        raise DateOutOfRangeError(f"{requested} is outside the data, which runs {first} to {last}")
    return requested


def output_file(published: Path, as_of: date) -> Path:
    """Return where the pull for a date goes: beside the published data, which git ignores."""
    return published.parent / "pulls" / f"headcount_{as_of.isoformat()}.csv"
