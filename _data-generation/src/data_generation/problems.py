"""Inject the data quality problems and record each affected row in the answer key."""

from datetime import timedelta

from data_generation import settings
from data_generation.organization import LOCATIONS, TEAMS
from data_generation.people import People
from data_generation.randomness import Stream


class Problems:
    """Damages source rows, one kind of problem per method."""

    def __init__(self, seed: int) -> None:
        """Start with an empty record of damage."""
        self.seed = seed
        self.log: list[dict] = []

    def note(self, problem: str, source: str, table: str, record_id: str) -> None:
        """Add one affected row to the answer key."""
        self.log.append(
            {"problem": problem, "source": source, "table_name": table, "record_id": record_id}
        )

    def _pick(self, name: str, rows: list[dict], count: float) -> tuple[Stream, list[dict]]:
        stream = Stream(self.seed, f"problems:{name}")
        return stream, stream.sample(rows, round(count))

    def unmatchable_email(self, employees: list[dict], hired: set[str], people: People) -> None:
        """Give some ATS hires a different home email in the HRIS, or none."""
        rows = [row for row in employees if row["employee_id"] in hired]
        stream, chosen = self._pick("email", rows, len(rows) * settings.UNMATCHABLE_EMAIL)
        for row in chosen:
            other = None
            if stream.chance(0.5):
                other = people.address(row["first_name"], row["last_name"], "example.net")
            row["personal_email"] = other
            self.note("unmatchable_email", "hris", "employee", row["employee_id"])

    def poor_exit_reasons(self, terminations: list[dict]) -> None:
        """Blank some exit reasons and make others vague."""
        missing = round(len(terminations) * settings.REASON_MISSING)
        vague = round(len(terminations) * settings.REASON_VAGUE)
        stream, chosen = self._pick("reasons", terminations, missing + vague)
        blank = {id(row) for row in stream.sample(chosen, missing)}
        for row in chosen:
            if id(row) in blank:
                row["reason_code"] = None
                problem = "missing_exit_reason"
            else:
                row["reason_code"] = stream.choice(("OTHER", "PERSONAL"))
                problem = "vague_exit_reason"
            self.note(problem, "hris", "termination", row["employee_id"])

    def late_entry(self, assignments: list[dict]) -> None:
        """Enter some job changes long after they took effect."""
        changes = [row for row in assignments if row["change_reason"] != "hire"]
        latest = settings.AS_OF - timedelta(days=90)
        eligible = [row for row in changes if row["effective_date"] <= latest]
        stream, chosen = self._pick("late", eligible, len(changes) * settings.LATE_ENTRY)
        for row in chosen:
            row["entered_date"] = row["effective_date"] + timedelta(days=stream.between(31, 90))
            self.note("late_entry", "hris", "job_assignment", row["assignment_id"])

    def retired_codes(
        self, source: str, table: str, rows: list[dict], key: str, date_column: str
    ) -> None:
        """Keep using an old org unit code after the reorganization."""
        old_codes = {team.code: team.replaces for team in TEAMS if team.replaces}
        later = [row for row in rows if row[date_column] >= settings.REORGANIZATION]
        eligible = [row for row in later if row["org_unit_code"] in old_codes]
        _, chosen = self._pick(f"retired:{table}", eligible, len(later) * settings.RETIRED_CODE)
        for row in chosen:
            row["org_unit_code"] = old_codes[row["org_unit_code"]]
            self.note("retired_org_code", source, table, row[key])

    def typed_locations(
        self, source: str, table: str, rows: list[dict], key: str, column: str
    ) -> None:
        """Replace location codes with names as people type them."""
        stream = Stream(self.seed, f"problems:location:{table}")
        spellings = {
            code: ((name, 12), *((other, 3) for other in others))
            for code, name, others in LOCATIONS
        }
        names = {code: name for code, name, _ in LOCATIONS}
        for row in rows:
            code = row[column]
            row[column] = stream.weighted(spellings[code])
            if row[column] != names[code]:
                self.note("typed_location", source, table, row[key])
