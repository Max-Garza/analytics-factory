"""Each data quality problem is present at its stated rate and recorded in the answer key."""

from data_generation import settings
from data_generation.build import Data
from data_generation.organization import LOCATIONS, TEAMS
from data_generation.tables import BY_NAME, SOURCES, TABLES


def _affected(data: Data, problem: str, table: str) -> set[str]:
    return {
        row["record_id"]
        for row in data["problem"]
        if row["problem"] == problem and row["table_name"] == table
    }


def test_no_shared_identifier(full: Data) -> None:
    """Some hires cannot be matched between the systems on home email."""
    applications = {row["application_id"]: row["candidate_id"] for row in full["application"]}
    emails = {row["candidate_id"]: row["email"] for row in full["candidate"]}
    personal = {row["employee_id"]: row["personal_email"] for row in full["employee"]}
    hires = [row for row in full["hire"] if row["employee_id"]]
    unmatched = [
        row
        for row in hires
        if personal[row["employee_id"]] != emails[applications[row["application_id"]]]
    ]
    assert 0.08 <= len(unmatched) / len(hires) <= 0.15


def test_duplicate_candidates(full: Data) -> None:
    """Some candidate profiles are a second profile of the same person."""
    people = [row["person_id"] for row in full["person_record"] if row["system"] == "ats"]
    further = len(people) - len(set(people))
    assert 0.03 <= further / len(people) <= 0.08
    assert len(_affected(full, "duplicate_candidate", "candidate")) == further


def test_rehires_get_a_new_identifier(full: Data) -> None:
    """A returning employee appears again under another employee_id."""
    people = [row["person_id"] for row in full["person_record"] if row["system"] == "hris"]
    repeats = len(people) - len(set(people))
    assert 0.02 <= repeats / len(people) <= 0.05
    assert len(_affected(full, "rehire", "employee")) == repeats


def test_poor_exit_reasons(full: Data) -> None:
    """Reasons are often missing or vague."""
    reasons = [row["reason_code"] for row in full["termination"]]
    assert 0.10 <= reasons.count(None) / len(reasons) <= 0.20
    vague = sum(reason in {"OTHER", "PERSONAL"} for reason in reasons)
    assert 0.15 <= vague / len(reasons) <= 0.25


def test_back_dated_entry(full: Data) -> None:
    """Some job changes were typed in more than 30 days after they took effect."""
    changes = [row for row in full["job_assignment"] if row["change_reason"] != "hire"]
    late = [row for row in changes if (row["entered_date"] - row["effective_date"]).days > 30]
    assert 0.05 <= len(late) / len(changes) <= 0.12
    assert {row["assignment_id"] for row in late} == _affected(full, "late_entry", "job_assignment")


def test_retired_org_codes(full: Data) -> None:
    """Some assignments after the reorganization still use a retired code."""
    retired = {team.replaces for team in TEAMS if team.replaces}
    later = [
        row for row in full["job_assignment"] if row["effective_date"] >= settings.REORGANIZATION
    ]
    old = [row for row in later if row["org_unit_code"] in retired]
    assert 0.03 <= len(old) / len(later) <= 0.10
    assert {row["assignment_id"] for row in old} == _affected(
        full, "retired_org_code", "job_assignment"
    )


def test_locations_are_typed_several_ways(full: Data) -> None:
    """Every location appears under at least three spellings in each system."""
    for table, column in (("job_assignment", "work_location"), ("requisition", "location")):
        typed = {row[column] for row in full[table]}
        for _, name, others in LOCATIONS:
            assert len(typed & {name, *others}) >= 3, (table, name)


def test_sources_do_not_flag_problems(small: Data) -> None:
    """No source column marks a record as damaged, rehired or duplicated."""
    words = ("rehire", "duplicate", "problem", "late", "retired_code", "person_id")
    for table in TABLES:
        if table.source in SOURCES:
            for column in table.columns:
                assert not any(word in column.name for word in words), column.name


def test_answer_key_identities_resolve(small: Data) -> None:
    """Every identity link points at a real record, and every record has one identity."""
    keys = {
        "hris": {row["employee_id"] for row in small["employee"]},
        "ats": {row["candidate_id"] for row in small["candidate"]},
    }
    for system, records in keys.items():
        linked = [row["record_id"] for row in small["person_record"] if row["system"] == system]
        assert sorted(linked) == sorted(records)
    for row in small["problem"]:
        table = BY_NAME[row["table_name"]]
        assert row["record_id"] in {item[table.key[0]] for item in small[table.name]}
