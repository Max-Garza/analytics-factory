"""Build each source system's document from the table definitions and notes about the source.

Documents live in the owning domain's folder. Paths are built from parts on purpose: a file
outside a domain that spells out one of its paths would block deleting that domain.
"""

from dataclasses import dataclass
from pathlib import Path

from data_generation.organization import DEPARTMENTS
from data_generation.tables import TABLES

REGENERATE = "uv run python -m data_generation docs"


@dataclass(frozen=True)
class Source:
    """What the table definitions cannot say about one source system.

    ``limitations`` is keyed by the problem names used in the answer key.
    """

    domain: str
    file: str
    title: str
    system: str
    records: str
    limitations: dict[str, str]


SOURCES: dict[str, Source] = {
    "mdm": Source(
        domain="master",
        file="master-data.md",
        title="Master data hub",
        system=(
            "The reference source for org units, locations and the company calendar, modeled "
            "as a data vault: hubs hold business keys, links hold relationships and satellites "
            "hold attributes over time. It holds no people."
        ),
        records=(
            "Data stewards maintain it. Org units are never deleted: the reorganization of "
            "2024-04-01 retired some teams and created their successors, some under another "
            "department. The departments are "
            + ", ".join(department.name for department in DEPARTMENTS)
            + "."
        ),
        limitations={
            "no_successor_mapping": "Nothing records which new team replaced which retired one.",
            "calendar_window": "The calendar covers only 2022-01-01 to 2026-11-30.",
        },
    ),
    "hris": Source(
        domain="hr",
        file="hris.md",
        title="HR information system (HRIS)",
        system=(
            "The system of record for employment, jobs, pay and exits, in normalized tables. "
            "Job and salary history are effective-dated. The data is one snapshot taken on "
            "2026-11-30."
        ),
        records=(
            "HR staff key a record when someone is hired, changes job or manager, gets a new "
            "salary or leaves. The effective date says when it applied; the entered date says "
            "when it was typed."
        ),
        limitations={
            "rehire": (
                "Someone who returns gets a new `employee_id`, so one person can have several "
                "records."
            ),
            "unmatchable_email": (
                "No identifier is shared with the applicant tracking system, and the home "
                "email of a hire is sometimes different or missing."
            ),
            "missing_exit_reason": "Many terminations have no `reason_code`.",
            "vague_exit_reason": "Many others say only `OTHER` or `PERSONAL`.",
            "late_entry": (
                "Some job changes are entered weeks after they took effect, so a report run at "
                "the time would have missed them."
            ),
            "retired_org_code": "Some rows use an org unit code retired by the reorganization.",
            "typed_location": "`work_location` is free text with several spellings per place.",
            "migrated_history": (
                "History before 2022 was migrated: managers on those rows are not reliable."
            ),
        },
    ),
    "ats": Source(
        domain="hr",
        file="ats.md",
        title="Applicant tracking system (ATS)",
        system=(
            "Candidates, requisitions and applications, with an activity log of every stage an "
            "application reached. `current_status` is the latest event. The data is one "
            "snapshot taken on 2026-11-30; recruiting history begins in late 2021."
        ),
        records=(
            "Candidates create profiles when they apply; recruiters open requisitions and log "
            "each stage. The system stops at the offer: it does not record whether someone who "
            "accepted ever started."
        ),
        limitations={
            "duplicate_candidate": "One person can have several candidate profiles.",
            "unmatchable_email": (
                "There is no employee identifier, so hires can only be matched to the HRIS on "
                "name, email and dates."
            ),
            "retired_org_code": "Some requisitions use a retired org unit code.",
            "typed_location": "`location` is free text with several spellings per place.",
        },
    ),
}


def render(name: str) -> str:
    """Return the Markdown document of one source."""
    source = SOURCES[name]
    lines = [
        f"# {source.title}",
        "",
        f"<!-- Generated: edit the generator, then run `{REGENERATE}`. -->",
        "",
        "Owners are listed in the [domain registry](../../registry.yml).",
        "",
        "## What it is",
        "",
        source.system,
        "",
        "## How records come to be",
        "",
        source.records,
        "",
        "## Known limitations",
        "",
        *(f"- {text}" for text in source.limitations.values()),
        "",
        "## Tables",
        "",
        f"Files are in `data/landing/{name}/` after running the generator.",
    ]
    for table in (table for table in TABLES if table.source == name):
        lines += [
            "",
            f"### {table.name}",
            "",
            f"{table.description} Key: {', '.join(f'`{column}`' for column in table.key)}.",
            "",
            "| Column | Type | Description |",
            "|---|---|---|",
            *(f"| `{c.name}` | {c.kind} | {c.description} |" for c in table.columns),
        ]
    return "\n".join(lines) + "\n"


def documents(root: Path) -> dict[Path, str]:
    """Return the documents of every source whose domain is present in the repository."""
    result = {}
    for name, source in SOURCES.items():
        domain = root / "domains" / source.domain
        if domain.is_dir():
            result[domain / "sources" / source.file] = render(name)
    return result


def stale(root: Path) -> list[Path]:
    """Return the documents that are missing or differ from what would be generated."""
    return [
        path
        for path, text in documents(root).items()
        if not path.is_file() or path.read_text(encoding="utf-8") != text
    ]


def write_documents(root: Path) -> list[Path]:
    """Write every out-of-date document and return the ones written."""
    changed = stale(root)
    texts = documents(root)
    for path in changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(texts[path], encoding="utf-8", newline="\n")
    return changed
