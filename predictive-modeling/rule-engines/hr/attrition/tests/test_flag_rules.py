"""Each rule's edges, what was known when, and the scoring, on made-up records."""

from datetime import date

import pandas as pd
import pytest
from flag_rules import can_score, flags, score


def day(text: str) -> pd.Timestamp:
    """A date."""
    return pd.Timestamp(text)


ASSIGNMENT = [
    "assignment_id",
    "employee_id",
    "effective_date",
    "entered_date",
    "job_code",
    "org_unit_code",
    "location_code",
    "change_reason",
]
PAY = ["compensation_id", "employee_id", "effective_date", "entered_date", "annual_salary"]


def change(number: int, effective: str, reason: str, entered: str | None = None) -> tuple:
    """A job record for E1."""
    return (f"A{number}", "E1", day(effective), day(entered or effective), "J", "U", "L", reason)


def flag(
    on: str,
    hired: str = "2020-01-01",
    changes: tuple = (),
    salary: int = 150,
    left: str | None = None,
) -> pd.DataFrame:
    """Flag one person in a job paid between 100 and 200."""
    return flags(
        day(on),
        pd.DataFrame(
            {
                "employee_id": ["E1"],
                "hire_date": [day(hired)],
                "termination_date": [None if left is None else day(left)],
            }
        ),
        pd.DataFrame([change(0, hired, "hire"), *changes], columns=ASSIGNMENT),
        pd.DataFrame([("C1", "E1", day(hired), day(hired), salary)], columns=PAY),
        pd.DataFrame({"job_code": ["J"], "pay_band_min": [100], "pay_band_max": [200]}),
        pd.DataFrame({"org_unit_code": ["U"], "department_name": ["Delivery"]}),
        pd.DataFrame({"location_code": ["L"], "location_name": ["Here"]}),
    )


def met(on: str, **kwargs: object) -> list[str]:
    """The rules the person meets."""
    row = flag(on, **kwargs).iloc[0]
    return [
        name for name in ("early_tenure", "low_pay", "promotion_wait", "new_manager") if row[name]
    ]


@pytest.mark.parametrize(
    ("on", "early"),
    [("2024-06-30", False), ("2024-07-01", True), ("2025-06-30", True), ("2025-07-01", False)],
)
def test_early_tenure_is_months_6_to_17(on: str, early: bool) -> None:
    """Complete months since hire."""
    assert met(on, hired="2024-01-01") == (["early_tenure"] if early else [])


@pytest.mark.parametrize(("salary", "low"), [(124, True), (125, False), (90, True)])
def test_low_pay_is_below_a_quarter_of_the_band(salary: int, low: bool) -> None:
    """Under the band counts too."""
    assert met("2022-01-01", salary=salary) == (["low_pay"] if low else [])


def test_promotion_wait_runs_from_promotion_or_else_hire() -> None:
    """36 complete months."""
    assert met("2022-12-31") == []
    assert met("2023-01-01") == ["promotion_wait"]
    assert met("2023-01-01", changes=(change(1, "2021-06-01", "promotion"),)) == []


def test_new_manager_lasts_12_months() -> None:
    """And not beyond."""
    moved = (change(1, "2021-03-01", "manager_change"),)

    assert met("2022-02-28", changes=moved) == ["new_manager"]
    assert met("2022-03-01", changes=moved) == []


def test_a_back_dated_promotion_is_unknown_until_entered() -> None:
    """It took effect in 2022 and was typed in two months late."""
    promoted = (change(1, "2022-12-01", "promotion", entered="2023-02-01"),)

    assert met("2023-01-01", changes=promoted) == ["promotion_wait"]
    assert met("2023-02-01", changes=promoted) == []


def test_entries_made_later_change_nothing() -> None:
    """Whatever they say took effect earlier."""
    late = (change(1, "2022-01-01", "manager_change", entered="2023-06-01"),)

    pd.testing.assert_frame_equal(
        flag("2023-01-01"), flag("2023-01-01", changes=late), check_dtype=False
    )


@pytest.mark.parametrize(
    ("hired", "salary", "level", "count"),
    [
        ("2021-06-01", 150, "low", 0),
        ("2021-06-01", 110, "medium", 1),
        ("2022-06-01", 110, "high", 2),
    ],
)
def test_level_counts_the_rules(hired: str, salary: int, level: str, count: int) -> None:
    """None, one, or two or more."""
    row = flag("2023-01-01", hired=hired, salary=salary).iloc[0]

    assert (row["level"], row["rules_met"]) == (level, count)


def test_only_those_employed_that_day_are_listed() -> None:
    """The last day counts; the day before hire does not."""
    assert len(flag("2023-01-01", left="2023-01-01")) == 1
    assert flag("2023-01-02", left="2023-01-01").empty
    assert flag("2019-12-31").empty


FLAGGED = pd.DataFrame(
    {"employee_id": ["E1", "E2", "E3", "E4"], "level": ["low", "medium", "medium", "low"]}
)


def test_score_counts_voluntary_exits_within_12_months() -> None:
    """Involuntary, earlier and later exits are not leavers; an empty level has no rate."""
    exits = pd.DataFrame(
        [
            ("E1", day("2025-12-31"), "voluntary"),
            ("E2", day("2025-03-01"), "voluntary"),
            ("E3", day("2025-03-01"), "involuntary"),
            ("E4", day("2026-01-01"), "voluntary"),
        ],
        columns=["employee_id", "termination_date", "termination_type"],
    )

    table = score(FLAGGED, exits, day("2025-01-01")).set_index("group")

    assert table["leavers"].to_dict() == {
        "low": 1,
        "medium": 1,
        "high": 0,
        "medium or high": 1,
        "all": 2,
    }
    assert table.loc["medium", "leaving_rate"] == 0.5
    assert table.loc["medium", "ratio_to_all"] == 1
    assert table.loc["medium or high", "share_of_leavers"] == 0.5
    assert pd.isna(table.loc["high", "leaving_rate"])
    assert table.loc["all", "as_of"] == date(2025, 1, 1)


def test_a_date_needs_12_full_months_of_data() -> None:
    """The last day of the period must be covered."""
    assert can_score(day("2025-01-01"), day("2025-12-31"))
    assert not can_score(day("2025-01-01"), day("2025-12-30"))
