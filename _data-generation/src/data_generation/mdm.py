"""Master data as a data vault: org units, locations and a calendar. No people."""

import hashlib
from datetime import date, timedelta

from data_generation import organization, settings
from data_generation.organization import COMPANY, DEPARTMENTS, LOCATIONS, TEAMS

_FIRST_LOAD = date(2015, 1, 1)
_HOLIDAYS = ((1, 1), (5, 4), (7, 6), (11, 11), (12, 24), (12, 25))
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def hash_key(*business_keys: str) -> str:
    """Return the data vault hash key of one or more business keys."""
    return hashlib.sha256("|".join(business_keys).encode()).hexdigest()[:32]


def master_tables() -> dict[str, list[dict]]:
    """Build the master data tables. They do not depend on the seed or on any employee."""
    tables: dict[str, list[dict]] = {
        name: []
        for name in (
            "hub_org_unit",
            "sat_org_unit",
            "link_org_unit_parent",
            "sat_org_unit_parent",
            "hub_location",
            "sat_location",
        )
    }
    day_before = settings.REORGANIZATION - timedelta(days=1)
    retired = {team.replaces for team in TEAMS if team.replaces}

    def unit(code: str, name: str, kind: str, parent: str | None, since: date) -> None:
        key = hash_key(code)
        tables["hub_org_unit"].append(
            {"org_unit_hk": key, "org_unit_code": code, "load_date": since, "record_source": "mdm"}
        )
        attributes = {"org_unit_hk": key, "name": name, "unit_type": kind}
        tables["sat_org_unit"].append({**attributes, "load_date": since, "status": "active"})
        if code in retired:
            tables["sat_org_unit"].append(
                {**attributes, "load_date": settings.REORGANIZATION, "status": "retired"}
            )
        if parent:
            link = hash_key(code, parent)
            tables["link_org_unit_parent"].append(
                {
                    "org_parent_hk": link,
                    "child_org_unit_hk": key,
                    "parent_org_unit_hk": hash_key(parent),
                    "load_date": since,
                    "record_source": "mdm",
                }
            )
            tables["sat_org_unit_parent"].append(
                {
                    "org_parent_hk": link,
                    "effective_from": since,
                    "effective_to": day_before if code in retired else None,
                }
            )

    unit(COMPANY[0], COMPANY[1], "company", None, _FIRST_LOAD)
    for department in DEPARTMENTS:
        unit(department.code, department.name, "department", COMPANY[0], _FIRST_LOAD)
    for team in TEAMS:
        since = settings.REORGANIZATION if team.replaces else _FIRST_LOAD
        unit(team.code, team.name, "team", team.department, since)

    for code, name, _ in LOCATIONS:
        key = hash_key(code)
        tables["hub_location"].append(
            {
                "location_hk": key,
                "location_code": code,
                "load_date": _FIRST_LOAD,
                "record_source": "mdm",
            }
        )
        tables["sat_location"].append(
            {
                "location_hk": key,
                "load_date": _FIRST_LOAD,
                "name": name,
                "is_remote": code == organization.REMOTE,
            }
        )
    tables["calendar"] = _calendar()
    return tables


def _calendar() -> list[dict]:
    days = (settings.AS_OF - settings.START).days + 1
    rows = []
    for offset in range(days):
        day = settings.START + timedelta(days=offset)
        rows.append(
            {
                "date": day,
                "year": day.year,
                "quarter": (day.month - 1) // 3 + 1,
                "month": day.month,
                "weekday": _WEEKDAYS[day.weekday()],
                "is_weekend": day.weekday() >= 5,
                "is_company_holiday": (day.month, day.day) in _HOLIDAYS,
            }
        )
    return rows
