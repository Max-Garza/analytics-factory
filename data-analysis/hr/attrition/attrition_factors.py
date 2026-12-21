"""What was true of each person at the start of each month, and whether they then left.

Pure functions over the published marts. Factors use effective dates: the question here is what
was true, not what the system showed at the time.
"""

import pandas as pd
from analytics_data.history import drop_replaced, whole_months

# The analysis stops here, so that later months can score a rule built on its findings.
LAST_MONTH = pd.Timestamp("2024-12-01")
# Round intervals chosen before looking at results. Each band includes its lower edge.
FACTORS = {
    "tenure": (
        "Months since hire",
        [0, 6, 12, 18, 24, 36, float("inf")],
        ["under 6", "6 to 11", "12 to 17", "18 to 23", "24 to 35", "36 or more"],
    ),
    "pay_position": (
        "Salary position in the pay band",
        [float("-inf"), 0.25, 0.5, 0.75, float("inf")],
        ["bottom quarter", "second quarter", "third quarter", "top quarter"],
    ),
    "promotion_wait": (
        "Months since promotion or hire",
        [0, 12, 24, 36, float("inf")],
        ["under 12", "12 to 23", "24 to 35", "36 or more"],
    ),
    "manager_change": (
        "Months since a new manager",
        [0, 6, 12, float("inf")],
        ["under 6", "6 to 11", "12 or more, or never"],
    ),
}


def _dates(frame: pd.DataFrame, *columns: str) -> pd.DataFrame:
    return frame.astype({column: "datetime64[ns]" for column in columns})


def _as_of(people: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Add the latest row of a history that had taken effect by each month's start."""
    history = _dates(history, "effective_date").sort_values("effective_date", kind="stable")
    return pd.merge_asof(
        people.sort_values("month_start", kind="stable"),
        history,
        left_on="month_start",
        right_on="effective_date",
        by="employee_id",
    ).drop(columns="effective_date")


def person_months(
    employee_months: pd.DataFrame,
    employees: pd.DataFrame,
    assignments: pd.DataFrame,
    compensation: pd.DataFrame,
    jobs: pd.DataFrame,
    last_month: pd.Timestamp = LAST_MONTH,
) -> pd.DataFrame:
    """Build one row per person and month for those employed as the month began.

    Args:
        employee_months: ``fct_employee_month``.
        employees: ``dim_employee``.
        assignments: ``fct_job_assignment``.
        compensation: ``fct_compensation``.
        jobs: ``dim_job``.
        last_month: Latest month to include.

    Returns:
        Each row's band for every factor, and ``left``: a voluntary exit during the month.
    """
    people = _dates(employee_months, "month_start")
    people = people[people["month_start"] <= last_month]
    hired = _dates(employees[["employee_id", "hire_date"]], "hire_date")
    people = people[["employee_id", "month_start", "is_voluntary_exit"]].merge(
        hired, on="employee_id"
    )
    # Someone hired during a month was not there to be at risk for all of it.
    people = people[people["hire_date"] <= people["month_start"]]

    jobs_held = drop_replaced(assignments, "assignment_id")
    salaries = drop_replaced(compensation, "compensation_id")
    people = _as_of(people, jobs_held[["employee_id", "effective_date", "job_code"]])
    people = _as_of(people, salaries[["employee_id", "effective_date", "annual_salary"]])
    for reason, column in (("promotion", "promoted_on"), ("manager_change", "new_manager_on")):
        changes = assignments[assignments["change_reason"] == reason]
        dated = changes[["employee_id", "effective_date"]].assign(
            **{column: changes["effective_date"].astype("datetime64[ns]")}
        )
        people = _as_of(people, dated)
    people = people.merge(jobs[["job_code", "pay_band_min", "pay_band_max"]], on="job_code")

    values = {
        "tenure": whole_months(people["hire_date"], people["month_start"]),
        "pay_position": (people["annual_salary"] - people["pay_band_min"])
        / (people["pay_band_max"] - people["pay_band_min"]),
        "promotion_wait": whole_months(
            people["promoted_on"].fillna(people["hire_date"]), people["month_start"]
        ),
        "manager_change": whole_months(people["new_manager_on"], people["month_start"]).fillna(
            float("inf")
        ),
    }
    result = people[["employee_id", "month_start"]].copy()
    result["left"] = people["is_voluntary_exit"].astype(bool)
    for name, (_, edges, labels) in FACTORS.items():
        # "Never" is infinite, which must still fall in the last band.
        number = values[name].clip(upper=10**9)
        result[name] = pd.cut(number, edges, right=False, labels=labels)
    return result.sort_values(["employee_id", "month_start"], ignore_index=True)


def rates(people: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Compare voluntary exit rates between bands.

    Args:
        people: What ``person_months`` returns.
        by: Factor columns to group by.

    Returns:
        Per band: person-months, exits, the annualized rate (monthly exits per person-month
        times twelve), and its ratio to the rate of everyone outside the band.
    """
    table = (
        people.groupby(by, observed=False)["left"]
        .agg(person_months="size", exits="sum")
        .reset_index()
    )
    rest_months = len(people) - table["person_months"]
    rest_exits = people["left"].sum() - table["exits"]
    table["annual_rate"] = (
        12 * table["exits"] / table["person_months"].where(table["person_months"] > 0)
    )
    rest_rate = 12 * rest_exits / rest_months.where(rest_months > 0)
    table["ratio_to_rest"] = table["annual_rate"] / rest_rate.where(rest_rate > 0)
    return table.round({"annual_rate": 4, "ratio_to_rest": 2})


def exit_reasons(terminations: pd.DataFrame) -> pd.DataFrame:
    """Count exits by type and recorded reason, showing how much is missing or vague."""
    named = terminations.fillna({"reason_code": "(none recorded)"})
    table = named.groupby(["termination_type", "reason_code"]).size().rename("exits").reset_index()
    total = table.groupby("termination_type")["exits"].transform("sum")
    table["share_of_type"] = (table["exits"] / total).round(4)
    return table


def tenure_at_exit(terminations: pd.DataFrame) -> pd.DataFrame:
    """Count exits by type and how long the person had been employed."""
    _, edges, labels = FACTORS["tenure"]
    banded = terminations.assign(
        tenure=pd.cut(terminations["tenure_months"], edges, right=False, labels=labels)
    )
    return (
        banded.groupby(["tenure", "termination_type"], observed=False)
        .size()
        .rename("exits")
        .reset_index()
    )
