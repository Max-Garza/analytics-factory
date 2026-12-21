"""The rolling arithmetic, over made-up months."""

import pandas as pd
import pytest
from attrition_rates import ROW_LIMIT, TooManyRowsError, breakdown, select, to_frame, trailing

MONTHS = list(pd.date_range("2024-01-01", periods=14, freq="MS"))


def frame(*rows: tuple[int, str, float, float]) -> pd.DataFrame:
    """Build rows of month number, department, headcount and voluntary exits."""
    return pd.DataFrame(
        [
            (MONTHS[month], department, "1", "Here", headcount, exits, exits, 0.0)
            for month, department, headcount, exits in rows
        ],
        columns=["month", "department", "level", "location", "headcount", "exits"]
        + ["voluntary", "involuntary"],
    )


STEADY = frame(*((month, "A", 10, 1) for month in range(14)))


def test_the_first_figure_has_a_full_year_behind_it() -> None:
    """Twelve exits over ten people."""
    figures = trailing(STEADY, MONTHS)

    assert figures["month"].tolist() == MONTHS[11:]
    assert figures["rate"].tolist() == pytest.approx([1.2, 1.2, 1.2])
    assert figures["voluntary_rate"].tolist() == pytest.approx([1.2] * 3)
    assert figures["involuntary_rate"].tolist() == [0, 0, 0]


def test_headcount_is_averaged_over_the_window() -> None:
    """Six months of ten and six of thirty are twenty people."""
    growing = frame(*((month, "A", 10 if month < 6 else 30, 1) for month in range(12)))

    figures = trailing(growing, MONTHS[:12])

    assert figures["headcount"].tolist() == [20]
    assert figures["rate"].tolist() == pytest.approx([0.6])


def test_groups_add_up_within_a_month_before_averaging() -> None:
    """Two departments of ten make twenty people, not two months of ten."""
    both = pd.concat([STEADY, frame(*((month, "B", 30, 0) for month in range(14)))])

    assert trailing(both, MONTHS)["headcount"].iloc[0] == 40
    assert trailing(select(both, {"department": ["B"]}), MONTHS)["headcount"].iloc[0] == 30
    assert trailing(select(both, {"department": []}), MONTHS)["headcount"].iloc[0] == 40


def test_months_without_the_group_do_not_lower_its_average() -> None:
    """As Cube averages: over the months that had anyone."""
    late = frame(*((month, "A", 10, 0) for month in range(6, 14)))

    assert trailing(late, MONTHS)["headcount"].iloc[0] == 10


def test_nobody_gives_no_rate_rather_than_zero() -> None:
    """A selection that matches no one."""
    figures = trailing(select(STEADY, {"department": ["Z"]}), MONTHS)

    assert figures["rate"].isna().all()
    assert figures["exits"].isna().all()


def test_breakdown_leaves_out_empty_groups_and_ranks_the_rest() -> None:
    """Highest first; a group gone before the window is absent."""
    rows = pd.concat([STEADY, frame((13, "B", 10, 5), (0, "C", 10, 0))])

    table = breakdown(rows, "department", MONTHS[13], MONTHS)

    assert table["department"].tolist() == ["A", "B"]


def test_cube_rows_are_read_and_a_cut_off_answer_is_refused() -> None:
    """Cube sends numbers as text."""
    row = {
        "workforce_overview.month.month": "2024-01-01T00:00:00.000",
        "workforce_overview.department_name": "A",
        "workforce_overview.job_level": 2,
        "workforce_overview.location_name": "Here",
        "workforce_overview.headcount": "10.0",
        "workforce_overview.exits": "1",
        "workforce_overview.voluntary_exits": "1",
        "workforce_overview.involuntary_exits": None,
    }

    assert to_frame([row]).iloc[0].tolist() == [MONTHS[0], "A", "2", "Here", 10, 1, 1, 0]
    with pytest.raises(TooManyRowsError):
        to_frame([row] * ROW_LIMIT)
