"""Decide what the issue about unreviewed source documents says, and whether to write it.

Pure functions only. The issue holds no document contents and no business owners: it may be
public.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import quote

from documents import Change

LABEL = "source-documents"
# Tells the job's own issue apart from others given the same label by hand.
MARKER = "<!-- source-documents-report -->"
CLOSING_COMMENT = "Every source document has been reviewed."
UPDATE_COMMENT = "What awaits review has changed; see the description above."
_SCRIPT = "uv run python analytics-platform/scripts/source_documents.py"
# The platform plugin's skill for each kind of entry.
_SKILLS = {"domains": "domain-sync", "tasks": "task-sync"}


@dataclass(frozen=True)
class Finding:
    """One entry's documents that await review, and who looks after the entry."""

    owner: str
    code_owners: tuple[str, ...]
    changes: tuple[Change, ...]


@dataclass(frozen=True)
class Issue:
    """An open issue carrying the job's label."""

    number: int
    body: str


@dataclass(frozen=True)
class Action:
    """What to do to the issue: ``create``, ``update``, ``close`` or ``none``."""

    kind: str
    number: int | None = None


def build_title(findings: Sequence[Finding]) -> str:
    """Count the documents that await review, each once however many entries list it."""
    paths = {change.path for finding in findings for change in finding.changes}
    return f"Source documents awaiting review: {len(paths)}"


def build_body(findings: Sequence[Finding], files_url: str) -> str:
    """Describe what awaits review.

    It holds no date or run number, so that unchanged findings give an identical body.

    Args:
        findings: One per affected entry.
        files_url: Address of the default branch's files, without a trailing slash.

    Returns:
        Markdown for the issue.
    """
    lines = [
        MARKER,
        "These source documents differ from the versions last reviewed. Review each entry's "
        "changes, update what they affect, then record the review in the same pull request.",
    ]
    for finding in findings:
        lines += ["", f"## `{finding.owner}`", "", f"Owners: {' '.join(finding.code_owners)}", ""]
        for change in finding.changes:
            name = f"`{change.path}`"
            if change.kind != "removed":
                name = f"[{name}]({files_url}/{quote(change.path)})"
            lines.append(f"- {change.kind}: {name}")
        kind, slug = finding.owner.split("/")
        lines += [
            "",
            f"To review with Claude Code, run `/platform:{_SKILLS[kind]} {slug}`. By hand:",
            "",
            "```sh",
            f"{_SCRIPT} diff {finding.owner}",
            f"{_SCRIPT} record {finding.owner}",
            "```",
        ]
    return "\n".join(lines) + "\n"


def decide(body: str | None, issues: Sequence[Issue]) -> Action:
    """Choose what to do, keeping at most one issue of the job's own.

    Args:
        body: What the issue should say, or None if nothing awaits review.
        issues: Open issues carrying the label.

    Returns:
        The action. With several issues of the job's own, the oldest is the one kept up to date.
    """
    own = sorted((item for item in issues if MARKER in item.body), key=lambda item: item.number)
    if not own:
        return Action("none" if body is None else "create")
    target = own[0]
    if body is None:
        return Action("close", target.number)
    unchanged = _comparable(body) == _comparable(target.body)
    return Action("none" if unchanged else "update", target.number)


def _comparable(body: str) -> str:
    # GitHub stores an issue edited in the browser with CRLF line endings.
    return body.replace("\r\n", "\n").strip()
