"""Totals, the trend window and what is withheld."""

import pandas as pd
import pytest
from report_content import (
    WITHHELD,
    ReportError,
    by_group,
    check_listing,
    report_month,
    risk_counts,
    to_frame,
    trend,
)


def row(month: str, department: str, location: str, headcount: int) -> dict:
    """A Cube row, with numbers as text."""
    return {
        "workforce_overview.month.month": f"{month}-01T00:00:00.000",
        "workforce_overview.department_name": department,
        "workforce_overview.location_name": location,
        "workforce_overview.headcount": str(headcount),
        "workforce_overview.hires": None,
        "workforce_overview.exits": "1",
    }


DATA = to_frame(
    [row(f"2024-{month:02}", "A", "Here", 10) for month in range(1, 13)]
    + [row("2024-12", "A", "There", 5), row("2023-12", "B", "Here", 99)]
)
MONTH = pd.Period("2024-12", "M")


def test_month_totals_add_across_the_other_dimension() -> None:
    """One row per department."""
    table = by_group(DATA, "department_name", MONTH)

    assert table.to_dict("records") == [
        {"Department": "A", "Headcount": 15, "Hires": 0, "Exits": 2}
    ]


def test_trend_is_12_months_for_the_company_and_each_group() -> None:
    """The thirteenth month back is left out."""
    table = trend(DATA, MONTH)

    company = table[table["Grouping"] == "Company"]
    assert len(company) == 12
    assert "B" not in set(table["Group"])
    assert company[company["Month"] == "2024-12"]["Headcount"].item() == 15


def test_month_defaults_to_the_last_and_must_have_data() -> None:
    """The message names the range."""
    assert report_month(DATA, None) == MONTH
    with pytest.raises(ReportError, match="2023-12 to 2024-12"):
        report_month(DATA, pd.Period("2025-01", "M"))


def test_no_rows_is_an_error() -> None:
    """Not an empty report."""
    with pytest.raises(ReportError):
        to_frame([])


def listing(**departments: int) -> pd.DataFrame:
    """People at low risk in departments of the given sizes."""
    return pd.DataFrame(
        [
            {"department_name": name, "location_name": "Here", "level": "low"}
            for name, size in departments.items()
            for _ in range(size)
        ]
    )


def withheld(**departments: int) -> set[str]:
    """Departments whose counts are not shown."""
    table = risk_counts(listing(**departments))
    hidden = table[(table["Grouping"] == "Department") & (table["Low"] == WITHHELD)]
    return set(hidden["Group"])


def test_large_groups_are_shown_with_every_level() -> None:
    """A level with nobody is zero."""
    table = risk_counts(listing(A=10, B=30))

    assert table.iloc[0].tolist() == ["Department", "A", 10, 10, 0, 0]


def test_a_lone_small_group_takes_another_with_it() -> None:
    """Otherwise subtraction would reveal it."""
    assert withheld(A=9, B=30, C=20) == {"A", "C"}


def test_small_groups_that_together_are_still_small_take_another() -> None:
    """Two people and three make five."""
    assert withheld(A=2, B=3, C=30, D=20) == {"A", "B", "D"}
    assert withheld(A=6, B=7, C=30) == {"A", "B"}
    assert withheld(A=3) == {"A"}


def test_a_list_from_other_data_is_refused() -> None:
    """Totals must agree."""
    check_listing(listing(A=15), DATA, MONTH)
    with pytest.raises(ReportError, match="out of date"):
        check_listing(listing(A=14), DATA, MONTH)
