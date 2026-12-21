"""Factor bands, the start-of-month rule and the cut-off, on a few made-up records."""

import pandas as pd
import pytest
from attrition_factors import exit_reasons, person_months, rates


def day(text: str) -> pd.Timestamp:
    """A date."""
    return pd.Timestamp(text)


JOBS = pd.DataFrame({"job_code": ["J"], "pay_band_min": [100], "pay_band_max": [200]})


def marts(months: list[str], left_in: str | None = None) -> list[pd.DataFrame]:
    """One person hired on 2022-01-15, followed through some months."""
    employee_months = pd.DataFrame(
        {
            "employee_id": "E1",
            "month_start": [day(month) for month in months],
            "is_voluntary_exit": [month == left_in for month in months],
        }
    )
    employees = pd.DataFrame({"employee_id": ["E1"], "hire_date": [day("2022-01-15")]})
    assignments = pd.DataFrame(
        [
            ("A1", "E1", day("2022-01-15"), "J", "hire"),
            ("A2", "E1", day("2023-03-01"), "J", "manager_change"),
            ("A3", "E1", day("2023-06-01"), "J", "promotion"),
        ],
        columns=["assignment_id", "employee_id", "effective_date", "job_code", "change_reason"],
    )
    compensation = pd.DataFrame(
        [
            ("C1", "E1", day("2022-01-15"), 110),
            # Two on one day: the later entry is the salary.
            ("C3", "E1", day("2023-04-01"), 160),
            ("C2", "E1", day("2023-04-01"), 140),
        ],
        columns=["compensation_id", "employee_id", "effective_date", "annual_salary"],
    )
    return [employee_months, employees, assignments, compensation]


def bands(month: str) -> dict[str, str]:
    """The factor bands at the start of one month."""
    row = person_months(*marts([month]), JOBS).iloc[0]
    return {name: row[name] for name in ("tenure", "pay_position", "promotion_wait")} | {
        "manager_change": row["manager_change"]
    }


def test_the_month_of_hire_is_left_out() -> None:
    """They were not there as it began."""
    assert person_months(*marts(["2022-01-01"]), JOBS).empty
    assert len(person_months(*marts(["2022-02-01"]), JOBS)) == 1


def test_bands_before_any_change() -> None:
    """Tenure counts complete months, and no new manager falls in the last band."""
    assert bands("2022-07-01") == {
        "tenure": "under 6",
        "pay_position": "bottom quarter",
        "promotion_wait": "under 12",
        "manager_change": "12 or more, or never",
    }
    assert bands("2022-08-01")["tenure"] == "6 to 11"


def test_changes_count_from_the_month_they_took_effect() -> None:
    """A new manager on the first of a month is known as it starts."""
    assert bands("2023-02-01")["manager_change"] == "12 or more, or never"
    assert bands("2023-03-01")["manager_change"] == "under 6"
    assert bands("2023-04-01")["pay_position"] == "third quarter"
    assert bands("2023-05-01")["promotion_wait"] == "12 to 23"
    assert bands("2023-06-01")["promotion_wait"] == "under 12"


def test_later_records_change_nothing() -> None:
    """Months after 2024 and changes made then are not used."""
    early = marts(["2024-11-01", "2024-12-01"])
    later = marts(["2024-11-01", "2024-12-01", "2025-01-01"], left_in="2025-01-01")
    later[3] = pd.concat(
        [later[3], pd.DataFrame([("C9", "E1", day("2025-01-01"), 199)], columns=later[3].columns)]
    )

    pd.testing.assert_frame_equal(person_months(*early, JOBS), person_months(*later, JOBS))


def test_rate_is_annualized_and_compared_with_the_rest() -> None:
    """One exit in two months of one band, one in ten of another."""
    people = pd.DataFrame(
        {
            "tenure": pd.Categorical(["a"] * 2 + ["b"] * 10, categories=["a", "b", "c"]),
            "left": [True, False] + [True] + [False] * 9,
        }
    )

    table = rates(people, ["tenure"])

    assert table["annual_rate"].tolist()[:2] == pytest.approx([6, 1.2])
    assert table["ratio_to_rest"].tolist()[:2] == [5, 0.2]
    assert table["person_months"].tolist() == [2, 10, 0]
    assert pd.isna(table["annual_rate"].iloc[2])


def test_missing_reasons_are_counted() -> None:
    """Coverage is part of the answer."""
    table = exit_reasons(
        pd.DataFrame({"termination_type": ["voluntary"] * 2, "reason_code": [None, "X"]})
    )

    assert table["reason_code"].tolist() == ["(none recorded)", "X"]
    assert table["share_of_type"].tolist() == [0.5, 0.5]
