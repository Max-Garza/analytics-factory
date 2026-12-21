"""Place effective-dated records on a date, as pure functions.

A history has one row per change, with ``effective_date`` saying when it applies and, where the
source records it, ``entered_date`` saying when anyone could have seen it.
"""

import pandas as pd


def drop_replaced(history: pd.DataFrame, identifier: str, by: str = "employee_id") -> pd.DataFrame:
    """Keep one record per day: of two effective the same day, the one with the higher ID.

    Args:
        history: The records.
        identifier: Column whose order is the order of entry.
        by: Column naming whose history a record belongs to.

    Returns:
        The records that still apply, ordered by ``by`` and effective date.
    """
    ordered = history.sort_values([by, "effective_date", identifier])
    return ordered.drop_duplicates([by, "effective_date"], keep="last")


def known(
    history: pd.DataFrame, on: pd.Timestamp, known_by: pd.Timestamp | None = None
) -> pd.DataFrame:
    """Keep the records effective on or before a date.

    Args:
        history: The records.
        on: The date of interest.
        known_by: If given, also leave out records entered after this date.
    """
    applies = history["effective_date"] <= on
    if known_by is not None:
        applies &= history["entered_date"] <= known_by
    return history[applies]


def in_force(
    history: pd.DataFrame,
    identifier: str,
    on: pd.Timestamp,
    known_by: pd.Timestamp | None = None,
    by: str = "employee_id",
) -> pd.DataFrame:
    """Return the record that applied on a date, one per ``by`` value that had any.

    Args:
        history: The records.
        identifier: Column whose order is the order of entry.
        on: The date of interest.
        known_by: If given, answer with only what had been entered by this date.
        by: Column naming whose history a record belongs to.
    """
    ordered = drop_replaced(known(history, on, known_by), identifier, by)
    return ordered.drop_duplicates(by, keep="last")


def whole_months(earlier: pd.Series, later: pd.Series | pd.Timestamp) -> pd.Series:
    """Count the complete months from each date to a later one; empty where there is no date."""
    if isinstance(later, pd.Timestamp):
        later = pd.Series(later, index=earlier.index)
    months = (later.dt.year - earlier.dt.year) * 12 + later.dt.month - earlier.dt.month
    return months - (later.dt.day < earlier.dt.day)
