"""How long a wait puts someone on the promotion wait list, and where the list is written."""

from datetime import date
from pathlib import Path

WAIT_YEARS = 3


def cutoff(as_of: date, years: int = WAIT_YEARS) -> date:
    """Return the latest wait start that has lasted the given number of years by a date.

    A wait that started on the cutoff is exactly that long, so it counts. For 29 February, the
    same day years earlier may not exist; 28 February is used, so a wait counts from that day.

    Args:
        as_of: The date the list is for.
        years: How many whole years the wait must have lasted.

    Returns:
        The same day and month, that many years before ``as_of``.
    """
    try:
        return as_of.replace(year=as_of.year - years)
    except ValueError:
        return as_of.replace(year=as_of.year - years, day=28)


def output_file(published: Path, as_of: date) -> Path:
    """Return where the list for a date goes: beside the published data, which git ignores."""
    return published.parent / "pulls" / f"promotion_wait_{as_of.isoformat()}.csv"
