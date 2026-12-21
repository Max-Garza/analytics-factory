"""Turn the true history into HRIS and ATS tables, plus the identity links behind them."""

from data_generation import organization
from data_generation.organization import DEPARTMENTS, LEVEL_TITLES
from data_generation.recruiting import Recruiting
from data_generation.workforce import Workforce


def hris_tables(workforce: Workforce, recruiting: Recruiting) -> dict[str, list[dict]]:
    """Build the HRIS tables.

    A hire's home email is the one on the candidate profile they were hired from.
    """
    emails = {
        application.employee_id: application.candidate.email
        for application in recruiting.applications
        if application.employee_id
    }
    employees = [
        {
            "employee_id": item.employee_id,
            "first_name": item.person.first,
            "last_name": item.person.last,
            "personal_email": emails.get(item.employee_id, item.person.email),
            "work_email": item.work_email,
            "hire_date": item.hire_date,
            "employment_status": "terminated" if item.termination_date else "active",
        }
        for item in workforce.employments
    ]
    profiles = []
    for department in DEPARTMENTS:
        for level, title in enumerate(LEVEL_TITLES, start=1):
            low, high = organization.pay_band(department.code, level)
            profiles.append(
                {
                    "job_code": organization.job_code(department.code, level),
                    "job_title": title.format(department.job_title),
                    "job_family": department.name,
                    "job_level": level,
                    "pay_band_min": low,
                    "pay_band_max": high,
                }
            )
    return {
        "employee": employees,
        "job_profile": profiles,
        "job_assignment": [dict(row) for row in workforce.assignments],
        "compensation": [dict(row) for row in workforce.compensations],
        "termination": [dict(row) for row in workforce.terminations],
    }


def ats_tables(recruiting: Recruiting) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Build the ATS tables and the answer key's identity tables.

    Identifiers are numbered in date order, so they reveal nothing about outcomes.

    Returns:
        The ATS tables, then the ``person_record`` and ``hire`` answer key tables.
    """
    applications = sorted(recruiting.applications, key=lambda item: item.stages[0][1])
    first_seen: dict[int, object] = {}
    for application in applications:
        first_seen.setdefault(id(application.candidate), application.stages[0][1])
    candidates = sorted(
        (item for item in recruiting.candidates if id(item) in first_seen),
        key=lambda item: first_seen[id(item)],
    )
    candidate_ids = {id(item): f"CAN{n:06}" for n, item in enumerate(candidates, start=1)}
    requisitions = sorted(recruiting.requisitions, key=lambda item: item.opened)
    requisition_ids = {id(item): f"REQ{n:05}" for n, item in enumerate(requisitions, start=1)}

    tables: dict[str, list[dict]] = {
        "candidate": [
            {
                "candidate_id": candidate_ids[id(item)],
                "first_name": item.person.first,
                "last_name": item.person.last,
                "email": item.email,
                "created_at": first_seen[id(item)],
            }
            for item in candidates
        ],
        "requisition": [
            {
                "requisition_id": requisition_ids[id(item)],
                "org_unit_code": item.team.code,
                "job_code": item.job_code,
                "location": item.team.location,
                "opened_date": item.opened,
                "closed_date": item.closed,
                "status": "filled" if item.closed else "open",
            }
            for item in requisitions
        ],
        "application": [],
        "application_event": [],
    }
    hires = []
    events = []
    for number, item in enumerate(applications, start=1):
        application_id = f"APP{number:06}"
        offered = any(name == "offer_extended" for name, _ in item.stages)
        tables["application"].append(
            {
                "application_id": application_id,
                "candidate_id": candidate_ids[id(item.candidate)],
                "requisition_id": requisition_ids[id(item.requisition)],
                "source_channel": item.channel,
                "applied_at": item.stages[0][1],
                "current_status": item.stages[-1][0],
                "offer_start_date": item.start_date if offered else None,
            }
        )
        events += [(at, application_id, name) for name, at in item.stages]
        if item.accepted:
            hires.append({"application_id": application_id, "employee_id": item.employee_id})
    tables["application_event"] = [
        {"event_id": f"EV{n:07}", "application_id": app, "event_type": name, "event_at": at}
        for n, (at, app, name) in enumerate(sorted(events), start=1)
    ]

    people = [
        {
            "person_id": item.person.person_id,
            "system": "ats",
            "record_id": candidate_ids[id(item)],
        }
        for item in candidates
    ]
    return tables, {"person_record": people, "hire": hires}
