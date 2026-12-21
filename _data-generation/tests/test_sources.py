"""The source tables are consistent, source-shaped, fictional and the right size."""

from datetime import date, datetime

from data_generation import settings
from data_generation.build import Data
from data_generation.tables import SOURCES, TABLES


def _column(data: Data, table: str, name: str) -> list:
    return [row[name] for row in data[table]]


def test_keys_are_unique_and_present(small: Data) -> None:
    """Every table's key identifies one row."""
    for table in TABLES:
        keys = [tuple(row[name] for name in table.key) for row in small[table.name]]
        assert keys, table.name
        assert len(keys) == len(set(keys)), table.name


def test_references_resolve(small: Data) -> None:
    """Rows point at rows that exist."""
    links = (
        ("job_assignment.employee_id", "employee.employee_id"),
        ("job_assignment.job_code", "job_profile.job_code"),
        ("job_assignment.org_unit_code", "hub_org_unit.org_unit_code"),
        ("job_assignment.manager_employee_id", "employee.employee_id"),
        ("compensation.employee_id", "employee.employee_id"),
        ("termination.employee_id", "employee.employee_id"),
        ("requisition.org_unit_code", "hub_org_unit.org_unit_code"),
        ("requisition.job_code", "job_profile.job_code"),
        ("application.candidate_id", "candidate.candidate_id"),
        ("application.requisition_id", "requisition.requisition_id"),
        ("application_event.application_id", "application.application_id"),
        ("sat_org_unit.org_unit_hk", "hub_org_unit.org_unit_hk"),
        ("link_org_unit_parent.child_org_unit_hk", "hub_org_unit.org_unit_hk"),
        ("link_org_unit_parent.parent_org_unit_hk", "hub_org_unit.org_unit_hk"),
        ("sat_org_unit_parent.org_parent_hk", "link_org_unit_parent.org_parent_hk"),
        ("sat_location.location_hk", "hub_location.location_hk"),
    )
    for source, target in links:
        values = set(_column(small, *source.split("."))) - {None}
        assert values <= set(_column(small, *target.split("."))), source


def test_history_is_kept(small: Data) -> None:
    """A job change adds a row, and the reorganization keeps the retired org units."""
    per_employee = _column(small, "job_assignment", "employee_id")
    assert len(per_employee) > len(set(per_employee))
    retired = [row for row in small["sat_org_unit"] if row["status"] == "retired"]
    assert retired and all(row["load_date"] == settings.REORGANIZATION for row in retired)
    ended = [row["effective_to"] for row in small["sat_org_unit_parent"] if row["effective_to"]]
    assert len(ended) == len(retired)


def test_master_data_holds_no_person(small: Data) -> None:
    """Org units, locations and calendar have no column naming or pointing at a person."""
    columns = {c.name for table in TABLES if table.source == "mdm" for c in table.columns}
    assert not {name for name in columns if "employee" in name or "manager" in name}
    assert "email" not in " ".join(columns)


def test_nothing_is_dated_after_the_snapshot(small: Data) -> None:
    """Every date and time is on or before the as-of date."""
    for table in TABLES:
        for row in small[table.name]:
            for value in row.values():
                if isinstance(value, datetime):
                    value = value.date()
                if isinstance(value, date):
                    assert value <= settings.AS_OF, (table.name, row)


def test_people_are_fictional(small: Data) -> None:
    """Addresses use reserved example domains, and no sensitive column exists."""
    emails = [
        *_column(small, "employee", "personal_email"),
        *_column(small, "employee", "work_email"),
        *_column(small, "candidate", "email"),
    ]
    for email in filter(None, emails):
        domain = email.split("@")[1]
        assert domain.endswith(("example.com", "example.org", "example.net")), email
    banned = ("phone", "birth", "gender", "ethnic", "ssn", "national", "address", "street")
    for table in TABLES:
        if table.source in SOURCES:
            for column in table.columns:
                assert not any(word in column.name for word in banned), column.name


def test_application_events_are_in_order(small: Data) -> None:
    """Each application starts with applying, moves forward and ends at its current status."""
    stages: dict[str, list] = {}
    for row in sorted(small["application_event"], key=lambda row: row["event_at"]):
        stages.setdefault(row["application_id"], []).append(row)
    for application in small["application"]:
        events = stages[application["application_id"]]
        assert events[0]["event_type"] == "applied"
        assert events[0]["event_at"] == application["applied_at"]
        assert events[-1]["event_type"] == application["current_status"]
        times = [event["event_at"] for event in events]
        assert times == sorted(times)


def test_every_hire_since_the_start_has_one_accepted_application(small: Data) -> None:
    """Recruiting stands behind every hire in the window, and no ATS table knows employees."""
    hired = [row["employee_id"] for row in small["hire"] if row["employee_id"]]
    expected = {
        row["employee_id"] for row in small["employee"] if row["hire_date"] >= settings.START
    }
    assert sorted(hired) == sorted(expected)
    statuses = {row["application_id"]: row["current_status"] for row in small["application"]}
    assert all(statuses[row["application_id"]] == "offer_accepted" for row in small["hire"])
    for table in TABLES:
        if table.source == "ats":
            assert not any("employee" in column.name for column in table.columns)


def test_full_size(full: Data) -> None:
    """Headcount, records, exits and applications fall in the specified ranges."""
    active = [row for row in full["employee"] if row["employment_status"] == "active"]
    ended = [r for r in full["termination"] if r["termination_date"] >= settings.START]
    assert 1080 <= len(active) <= 1320
    assert 1980 <= len(full["employee"]) <= 2420
    assert 850 <= len(ended) <= 1050
    assert 45_000 <= len(full["application"]) <= 55_000
    assert len(active) + len(full["termination"]) == len(full["employee"])
    first_day = min(row["date"] for row in full["calendar"])
    assert (first_day, max(row["date"] for row in full["calendar"])) == (
        settings.START,
        settings.AS_OF,
    )
