"""Turn Cube rows and the risk list into the report's tables, as pure functions."""

from collections.abc import Mapping, Sequence

import pandas as pd

VIEW = "workforce_overview"
MEASURES = {"headcount": "Headcount", "hires": "Hires", "exits": "Exits"}
GROUPS = {"department_name": "Department", "location_name": "Location"}
LEVELS = {"low": "Low", "medium": "Medium", "high": "High"}
MONTHS = 12
SMALLEST_GROUP = 10
WITHHELD = "withheld"
ROW_LIMIT = 50_000
QUERY = {
    "measures": [f"{VIEW}.{name}" for name in MEASURES],
    "dimensions": [f"{VIEW}.{name}" for name in GROUPS],
    "timeDimensions": [{"dimension": f"{VIEW}.month", "granularity": "month"}],
    "limit": ROW_LIMIT,
}


class ReportError(RuntimeError):
    """Raised when a correct report cannot be made."""


def to_frame(rows: Sequence[Mapping]) -> pd.DataFrame:
    """Turn Cube's answer to ``QUERY`` into one row per month, department and location.

    Raises:
        ReportError: If there are no rows, or so many that some may be missing.
    """
    if not rows:
        raise ReportError("Cube returned no data")
    if len(rows) >= ROW_LIMIT:
        raise ReportError(f"Cube returned {ROW_LIMIT} rows, so some may be missing")
    frame = pd.DataFrame(
        [
            {"month": row[f"{VIEW}.month.month"]}
            | {name: str(row[f"{VIEW}.{name}"]) for name in GROUPS}
            | {name: int(float(row[f"{VIEW}.{name}"] or 0)) for name in MEASURES}
            for row in rows
        ]
    )
    frame["month"] = pd.to_datetime(frame["month"]).dt.to_period("M")
    return frame


def report_month(data: pd.DataFrame, requested: pd.Period | None) -> pd.Period:
    """Choose the month to report: the one asked for, or the last of the data.

    Raises:
        ReportError: If the month has no data.
    """
    first, last = data["month"].min(), data["month"].max()
    if requested is None:
        return last
    if requested not in set(data["month"]):
        raise ReportError(f"{requested} has no data, which runs {first} to {last}")
    return requested


def by_group(data: pd.DataFrame, group: str, month: pd.Period) -> pd.DataFrame:
    """Total one month's figures by department or location."""
    rows = data[data["month"] == month]
    table = rows.groupby(group, as_index=False)[list(MEASURES)].sum()
    return table.rename(columns={group: GROUPS[group], **MEASURES})


def trend(data: pd.DataFrame, month: pd.Period) -> pd.DataFrame:
    """List the 12 months ending at ``month``: the company, then each department and location."""
    rows = data[(data["month"] > month - MONTHS) & (data["month"] <= month)]
    parts = [rows.assign(Grouping="Company", Group="All")]
    parts += [rows.assign(Grouping=title, Group=rows[column]) for column, title in GROUPS.items()]
    table = (
        pd.concat(parts)
        .groupby(["Grouping", "Group", "month"], as_index=False, sort=False)[list(MEASURES)]
        .sum()
    )
    table["month"] = table["month"].astype(str)
    return table.rename(columns={"month": "Month", **MEASURES})


def _withheld(sizes: pd.Series) -> set[str]:
    """Choose the groups whose level counts must not be shown.

    Small groups are withheld. Because another table gives the totals, the withheld ones
    could be subtracted out, so there must be at least two of them holding enough people.
    """
    hidden = set(sizes[sizes < SMALLEST_GROUP].index)
    if not hidden:
        return hidden
    for name in sizes.drop(labels=list(hidden)).sort_values(kind="stable").index:
        if len(hidden) > 1 and sizes[list(hidden)].sum() >= SMALLEST_GROUP:
            break
        hidden.add(name)
    return hidden


def risk_counts(listing: pd.DataFrame) -> pd.DataFrame:
    """Count staff at each risk level by department and by location.

    Args:
        listing: The risk flag's list, one row per person.

    Returns:
        A row per group; small groups and enough others have their counts withheld.
    """
    tables = []
    for column, title in GROUPS.items():
        counts = pd.crosstab(listing[column], listing["level"])
        counts = counts.reindex(columns=list(LEVELS), fill_value=0)
        sizes = counts.sum(axis=1)
        shown = counts.astype(object)
        shown.loc[list(_withheld(sizes))] = WITHHELD
        shown = shown.rename(columns=LEVELS)
        shown.insert(0, "People", sizes)
        tables.append(
            shown.reset_index(names="Group").assign(Grouping=title)[
                ["Grouping", "Group", "People", *LEVELS.values()]
            ]
        )
    return pd.concat(tables, ignore_index=True)


def check_listing(listing: pd.DataFrame, data: pd.DataFrame, month: pd.Period) -> None:
    """Make sure the risk list covers the same people the headcount counts.

    Raises:
        ReportError: If the totals differ, which means the list is from other data.
    """
    headcount = int(data.loc[data["month"] == month, "headcount"].sum())
    if len(listing) != headcount:
        raise ReportError(
            f"the risk list has {len(listing)} people but headcount is {headcount}, "
            "so it is out of date: write it again"
        )
