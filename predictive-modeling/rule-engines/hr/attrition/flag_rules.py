"""The attrition risk rules and their scoring, as pure functions over the published marts.

The rules are the bands the attrition analysis found, fixed before scoring. A flag for a date
uses only what had been entered by then, so it is what could have been said at the time.
"""

import pandas as pd
from analytics_data.history import in_force, known, whole_months

RULES = {
    "early_tenure": "6 to 17 months since hire",
    "low_pay": "salary in the bottom quarter of the pay band",
    "promotion_wait": "36 or more months since promotion or hire",
    "new_manager": "a new manager in the past 12 months",
}
# Each quarter of the year after the data the rules were chosen from.
SCORE_DATES = [pd.Timestamp(2025, month, 1) for month in (1, 4, 7, 10)]
HORIZON = pd.DateOffset(months=12)


def _dates(frame: pd.DataFrame, *columns: str) -> pd.DataFrame:
    return frame.astype({column: "datetime64[ns]" for column in columns})


def flags(
    on: pd.Timestamp,
    employees: pd.DataFrame,
    assignments: pd.DataFrame,
    compensation: pd.DataFrame,
    jobs: pd.DataFrame,
    org_units: pd.DataFrame,
    locations: pd.DataFrame,
) -> pd.DataFrame:
    """Flag everyone employed on a date.

    Args:
        on: The date to flag.
        employees: ``dim_employee``.
        assignments: ``fct_job_assignment``.
        compensation: ``fct_compensation``.
        jobs: ``dim_job``.
        org_units: ``dim_org_unit``.
        locations: ``dim_location``.

    Returns:
        One row per person, ordered by ID: department and location, a column per rule,
        ``rules_met`` and ``level``.
    """
    employees = _dates(employees, "hire_date", "termination_date")
    assignments = _dates(assignments, "effective_date", "entered_date")
    compensation = _dates(compensation, "effective_date", "entered_date")
    left = employees["termination_date"]
    employed = employees[(employees["hire_date"] <= on) & (left.isna() | (left >= on))]

    job = in_force(assignments, "assignment_id", on, known_by=on)
    salary = in_force(compensation, "compensation_id", on, known_by=on)
    people = (
        employed[["employee_id", "hire_date"]]
        .merge(job[["employee_id", "job_code", "org_unit_code", "location_code"]])
        .merge(salary[["employee_id", "annual_salary"]])
        .merge(jobs[["job_code", "pay_band_min", "pay_band_max"]], on="job_code")
        .merge(org_units[["org_unit_code", "department_name"]], on="org_unit_code")
        .merge(locations[["location_code", "location_name"]], on="location_code")
    )
    changes = known(assignments, on, known_by=on)
    for reason, column in (("promotion", "promoted_on"), ("manager_change", "new_manager_on")):
        dated = changes[changes["change_reason"] == reason]
        latest = dated.groupby("employee_id", as_index=False)["effective_date"].max()
        people = people.merge(latest.rename(columns={"effective_date": column}), how="left")

    tenure = whole_months(people["hire_date"], on)
    position = (people["annual_salary"] - people["pay_band_min"]) / (
        people["pay_band_max"] - people["pay_band_min"]
    )
    waited = whole_months(people["promoted_on"].fillna(people["hire_date"]), on)

    result = people[["employee_id", "department_name", "location_name"]].copy()
    result["early_tenure"] = tenure.between(6, 17)
    result["low_pay"] = position < 0.25
    result["promotion_wait"] = waited >= 36
    result["new_manager"] = whole_months(people["new_manager_on"], on) < 12
    result["rules_met"] = result[list(RULES)].sum(axis=1)
    result["level"] = result["rules_met"].clip(upper=2).map({0: "low", 1: "medium", 2: "high"})
    return result.sort_values("employee_id", ignore_index=True)


def can_score(on: pd.Timestamp, last_day: pd.Timestamp) -> bool:
    """Say whether the data covers the whole 12 months from a date."""
    return on + HORIZON - pd.Timedelta(days=1) <= last_day


def score(flagged: pd.DataFrame, terminations: pd.DataFrame, on: pd.Timestamp) -> pd.DataFrame:
    """Compare one date's flags with who then left voluntarily.

    Args:
        flagged: What ``flags`` returned for ``on``.
        terminations: ``fct_termination``.
        on: The date flagged.

    Returns:
        A row per level, one for medium and high together and one for everyone:
        ``people``, ``share_of_people``, ``leavers``, ``leaving_rate`` (of those in the
        group), ``ratio_to_all`` and ``share_of_leavers`` (of everyone who left, the part in
        the group).
    """
    ends = _dates(terminations, "termination_date")
    voluntary = ends[
        (ends["termination_type"] == "voluntary")
        & (ends["termination_date"] >= on)
        & (ends["termination_date"] < on + HORIZON)
    ]
    gone = flagged["employee_id"].isin(voluntary["employee_id"])
    groups = {
        "low": flagged["level"] == "low",
        "medium": flagged["level"] == "medium",
        "high": flagged["level"] == "high",
        "medium or high": flagged["level"] != "low",
        "all": pd.Series(True, index=flagged.index),
    }
    everyone = gone.mean() if len(flagged) else 0
    rows = []
    for group, members in groups.items():
        people, leavers = int(members.sum()), int((members & gone).sum())
        rate = leavers / people if people else None
        rows.append(
            {
                "as_of": on.date(),
                "group": group,
                "people": people,
                "share_of_people": people / len(flagged) if len(flagged) else None,
                "leavers": leavers,
                "leaving_rate": rate,
                "ratio_to_all": rate / everyone if people and everyone else None,
                "share_of_leavers": leavers / gone.sum() if gone.sum() else None,
            }
        )
    return pd.DataFrame(rows).round(
        {"share_of_people": 4, "leaving_rate": 4, "ratio_to_all": 2, "share_of_leavers": 4}
    )
