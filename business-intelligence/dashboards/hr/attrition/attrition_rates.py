"""Turn monthly figures from Cube into trailing 12-month attrition, as pure functions.

The arithmetic follows Cube's measures: exits over the window, divided by headcount averaged
over the months in which the selection had anyone.
"""

from collections.abc import Collection, Mapping, Sequence

import pandas as pd

VIEW = "workforce_overview"
WINDOW = 12
DIMENSIONS = {"department": "department_name", "level": "job_level", "location": "location_name"}
MEASURES = {
    "headcount": "headcount",
    "exits": "exits",
    "voluntary": "voluntary_exits",
    "involuntary": "involuntary_exits",
}
RATES = {"rate": "exits", "voluntary_rate": "voluntary", "involuntary_rate": "involuntary"}
ROW_LIMIT = 50_000
# The one query the dashboard makes: every month by department, level and location.
QUERY = {
    "measures": [f"{VIEW}.{name}" for name in MEASURES.values()],
    "dimensions": [f"{VIEW}.{name}" for name in DIMENSIONS.values()],
    "timeDimensions": [{"dimension": f"{VIEW}.month", "granularity": "month"}],
    "limit": ROW_LIMIT,
}


class TooManyRowsError(RuntimeError):
    """Raised when Cube's answer may have been cut off."""


def to_frame(rows: Sequence[Mapping]) -> pd.DataFrame:
    """Turn Cube's answer to ``QUERY`` into one row per month and group.

    Raises:
        TooManyRowsError: If the answer filled the row limit.
    """
    if len(rows) >= ROW_LIMIT:
        raise TooManyRowsError(f"Cube returned {ROW_LIMIT} rows, so some may be missing")
    columns = ["month", *DIMENSIONS, *MEASURES]
    frame = pd.DataFrame(
        [
            [
                row[f"{VIEW}.month.month"],
                *(str(row[f"{VIEW}.{name}"]) for name in DIMENSIONS.values()),
                *(float(row[f"{VIEW}.{name}"] or 0) for name in MEASURES.values()),
            ]
            for row in rows
        ],
        columns=columns,
    )
    frame["month"] = pd.to_datetime(frame["month"])
    return frame


def select(frame: pd.DataFrame, chosen: Mapping[str, Collection[str]]) -> pd.DataFrame:
    """Keep the rows matching every filter; a filter with nothing chosen keeps all."""
    for column, values in chosen.items():
        if values:
            frame = frame[frame[column].isin(values)]
    return frame


def trailing(frame: pd.DataFrame, months: Sequence[pd.Timestamp]) -> pd.DataFrame:
    """Return the trailing 12-month figures for each month with a full year of data behind it.

    Args:
        frame: Rows of the selection.
        months: Every month of the data, in order, whether or not the selection has rows.

    Returns:
        One row per month: exits by type, average headcount and rates. All are empty where the
        selection had no one in the window, which is not the same as a rate of zero.
    """
    monthly = frame.groupby("month")[list(MEASURES)].sum().reindex(pd.Index(months, name="month"))
    window = monthly.rolling(WINDOW, min_periods=1)
    result = window[["exits", "voluntary", "involuntary"]].sum()
    result["headcount"] = window["headcount"].mean()
    for rate, exits in RATES.items():
        result[rate] = result[exits] / result["headcount"].where(result["headcount"] > 0)
    return result.iloc[WINDOW - 1 :].reset_index()


def breakdown(
    frame: pd.DataFrame, by: str, end: pd.Timestamp, months: Sequence[pd.Timestamp]
) -> pd.DataFrame:
    """Compare the groups of one dimension over the 12 months ending at ``end``.

    Returns:
        One row per group that had anyone in the window, highest rate first.
    """
    rows = []
    for value, group in frame.groupby(by):
        figures = trailing(group, months)
        figures = figures[(figures["month"] == end) & (figures["headcount"] > 0)]
        rows.extend({by: value, **record} for record in figures.to_dict("records"))
    columns = [by, "month", "exits", "voluntary", "involuntary", "headcount", *RATES]
    return pd.DataFrame(rows, columns=columns).sort_values("rate", ascending=False)
