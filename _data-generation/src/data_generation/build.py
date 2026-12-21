"""Build every source table and the answer key in memory. Touches no files."""

import hashlib

from data_generation import settings
from data_generation.mdm import master_tables
from data_generation.people import People
from data_generation.problems import Problems
from data_generation.recruiting import simulate_recruiting
from data_generation.sources import ats_tables, hris_tables
from data_generation.tables import TABLES, Table
from data_generation.workforce import simulate_workforce

Data = dict[str, list[dict]]


def build(seed: int = settings.DEFAULT_SEED, scale: float = 1.0) -> Data:
    """Generate the data set.

    The same code, seed and scale always give the same result: nothing here reads the clock,
    the file system or the environment.

    Args:
        seed: Seed for every draw.
        scale: Size relative to the full data set of about 1,200 current staff.

    Returns:
        Rows by table name, each sorted by the table's key with columns in defined order.

    Raises:
        ValueError: If the scale is outside the supported range.
    """
    if not settings.MIN_SCALE <= scale <= settings.MAX_SCALE:
        raise ValueError(f"scale must be from {settings.MIN_SCALE} to {settings.MAX_SCALE}")
    people = People(seed)
    workforce = simulate_workforce(seed, scale, people)
    recruiting = simulate_recruiting(seed, scale, people, workforce)
    hris = hris_tables(workforce, recruiting)
    ats, answers = ats_tables(recruiting)
    answers["person_record"] += [
        {"person_id": item.person.person_id, "system": "hris", "record_id": item.employee_id}
        for item in workforce.employments
    ]

    problems = Problems(seed)
    hired = {row["employee_id"] for row in answers["hire"] if row["employee_id"]}
    problems.unmatchable_email(hris["employee"], hired, people)
    problems.poor_exit_reasons(hris["termination"])
    problems.late_entry(hris["job_assignment"])
    assignment = ("hris", "job_assignment", hris["job_assignment"], "assignment_id")
    requisition = ("ats", "requisition", ats["requisition"], "requisition_id")
    problems.retired_codes(*assignment, "effective_date")
    problems.retired_codes(*requisition, "opened_date")
    problems.typed_locations(*assignment, "work_location")
    problems.typed_locations(*requisition, "location")
    # Addresses are unique, so an address identifies the profile that was numbered later.
    by_email = {row["email"]: row["candidate_id"] for row in ats["candidate"]}
    for candidate in recruiting.candidates:
        if candidate.duplicate and candidate.email in by_email:
            problems.note("duplicate_candidate", "ats", "candidate", by_email[candidate.email])
    for item in workforce.employments:
        if item.rehire:
            problems.note("rehire", "hris", "employee", item.employee_id)
    answers["problem"] = problems.log

    data = {**master_tables(), **hris, **ats, **answers}
    return {table.name: _shape(data[table.name], table) for table in TABLES}


def _shape(rows: list[dict], table: Table) -> list[dict]:
    names = [column.name for column in table.columns]
    ordered = sorted(rows, key=lambda row: tuple(row[name] for name in table.key))
    return [{name: row[name] for name in names} for row in ordered]


def digest(data: Data) -> str:
    """Return a fingerprint of the logical content: tables, columns, types and rows."""
    result = hashlib.sha256()
    for table in TABLES:
        columns = [(column.name, column.kind) for column in table.columns]
        result.update(repr((table.source, table.name, columns)).encode())
        for row in data[table.name]:
            result.update(repr(tuple(row.values())).encode())
    return result.hexdigest()
