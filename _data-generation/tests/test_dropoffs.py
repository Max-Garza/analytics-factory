"""The hiring and attrition drop-offs can be measured from the source tables."""

from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from datetime import date

import pytest
from data_generation import settings
from data_generation.build import Data
from data_generation.dates import add_months, whole_months

MONTHS = tuple(add_months(settings.START, index) for index in range(59))


def _stages(data: Data) -> dict[str, dict[str, date]]:
    """Return the day of each stage of every application."""
    stages: dict[str, dict[str, date]] = {}
    for row in data["application_event"]:
        stages.setdefault(row["application_id"], {})[row["event_type"]] = row["event_at"].date()
    return stages


def test_slow_scheduling_loses_candidates(full: Data) -> None:
    """Waiting over 14 days for an interview at least doubles withdrawals."""
    seen, withdrew = Counter(), Counter()
    for events in _stages(full).values():
        if "interview_scheduled" in events:
            slow = (events["interview_scheduled"] - events["screened"]).days > 14
            seen[slow] += 1
            withdrew[slow] += "withdrawn" in events
    assert withdrew[True] / seen[True] >= 2 * withdrew[False] / seen[False]


def test_one_location_declines_more_offers(full: Data) -> None:
    """One location's offers are declined at least 1.5 times as often as elsewhere."""
    typed = {name.lower() for name in ("Osterfell", "Oster Fell", "Osterfel")}
    where = {row["requisition_id"]: row["location"].lower() in typed for row in full["requisition"]}
    requisition = {row["application_id"]: row["requisition_id"] for row in full["application"]}
    offers, declined = Counter(), Counter()
    for application_id, events in _stages(full).items():
        if "offer_extended" in events:
            high = where[requisition[application_id]]
            offers[high] += 1
            declined[high] += "offer_declined" in events
    assert declined[True] / offers[True] >= 1.5 * declined[False] / offers[False]


def test_some_accepted_offers_never_start(full: Data) -> None:
    """A few accepted offers have no employment record, and no source says why."""
    accepted = full["hire"]
    missing = [row for row in accepted if not row["employee_id"]]
    assert 0.03 <= len(missing) / len(accepted) <= 0.08
    statuses = {row["application_id"]: row["current_status"] for row in full["application"]}
    assert {statuses[row["application_id"]] for row in missing} == {"offer_accepted"}


@dataclass(frozen=True)
class Exposure:
    """One employee in one month, described only by data dated on or before its first day."""

    employee_id: str
    early: bool
    longer: bool
    low_pay: bool
    overdue: bool
    manager_change: bool
    left: bool

    @property
    def any_factor(self) -> bool:
        """Say whether any attrition factor applies."""
        return self.early or self.low_pay or self.overdue or self.manager_change


def _history(rows: list[dict], key: str) -> dict[str, tuple[list, list]]:
    grouped: dict[str, list] = {}
    for row in sorted(rows, key=lambda row: (row["effective_date"], row[key])):
        grouped.setdefault(row["employee_id"], []).append(row)
    return {
        employee: ([row["effective_date"] for row in own], own) for employee, own in grouped.items()
    }


@pytest.fixture(scope="module")
def exposures(full: Data) -> list[Exposure]:
    """Every employee-month in the window."""
    bands = {
        row["job_code"]: (row["pay_band_min"], row["pay_band_max"]) for row in full["job_profile"]
    }
    jobs = _history(full["job_assignment"], "assignment_id")
    pay = _history(full["compensation"], "compensation_id")
    exits = {row["employee_id"]: row for row in full["termination"]}
    result = []
    for person in full["employee"]:
        employee = person["employee_id"]
        job_dates, job_rows = jobs[employee]
        pay_dates, pay_rows = pay[employee]
        promotions = [person["hire_date"]] + [
            row["effective_date"] for row in job_rows if row["change_reason"] == "promotion"
        ]
        manager_changes = [
            now["effective_date"]
            for before, now in zip(job_rows, job_rows[1:], strict=False)
            if now["manager_employee_id"] != before["manager_employee_id"]
        ]
        ending = exits.get(employee)
        for month in MONTHS:
            if person["hire_date"] >= month:
                continue
            if ending and ending["termination_date"] < month:
                break
            job = job_rows[bisect_right(job_dates, month) - 1]
            salary = pay_rows[bisect_right(pay_dates, month) - 1]["annual_salary"]
            low, high = bands[job["job_code"]]
            tenure = whole_months(person["hire_date"], month)
            promoted = max(day for day in promotions if day <= month)
            result.append(
                Exposure(
                    employee,
                    early=6 <= tenure <= 18,
                    longer=tenure > 18,
                    low_pay=salary < low + (high - low) * 0.25,
                    overdue=whole_months(promoted, month) >= 30,
                    manager_change=any(
                        add_months(month, -6) <= day <= month for day in manager_changes
                    ),
                    left=bool(
                        ending
                        and ending["termination_type"] == "voluntary"
                        and ending["termination_date"] < add_months(month, 1)
                    ),
                )
            )
    return result


def _rate(rows: list[Exposure]) -> float:
    return sum(row.left for row in rows) / len(rows)


def test_early_tenure_leaves_more(exposures: list[Exposure]) -> None:
    """Months 6 to 18 of service lose people at least 1.5 times as fast as later ones."""
    early = [row for row in exposures if row.early]
    longer = [row for row in exposures if row.longer]
    assert _rate(early) >= 1.5 * _rate(longer)


@pytest.mark.parametrize("factor", ["low_pay", "overdue", "manager_change"])
def test_pay_promotion_and_manager_raise_exits(exposures: list[Exposure], factor: str) -> None:
    """Each factor raises the monthly voluntary exit rate at least 1.3 times."""
    with_it = [row for row in exposures if getattr(row, factor)]
    without = [row for row in exposures if not getattr(row, factor)]
    assert _rate(with_it) >= 1.3 * _rate(without)


def test_exits_are_not_fully_predictable(exposures: list[Exposure]) -> None:
    """Some leave with no factor, and most people who have one stay."""
    leavers = [row for row in exposures if row.left]
    assert sum(not row.any_factor for row in leavers) >= 0.2 * len(leavers)
    exposed = {row.employee_id for row in exposures if row.any_factor}
    left = {row.employee_id for row in leavers if row.any_factor}
    assert len(left) < 0.5 * len(exposed)
