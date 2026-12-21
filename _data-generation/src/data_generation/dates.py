"""Month arithmetic."""

from datetime import date


def add_months(day: date, months: int) -> date:
    """Return the first day of the month that is ``months`` after the month of ``day``."""
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def whole_months(start: date, end: date) -> int:
    """Return the number of complete months from start to end."""
    return (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)
