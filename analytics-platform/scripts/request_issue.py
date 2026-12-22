"""Decide what the GitHub issue for a request brief says and who it calls on.

Pure functions only. The issue is public: it adds nothing to the brief but its gaps and, when the
request is too vague to plan, the GitHub handles of the code owners.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from brief_format import BUSINESS_AREA, NEED, REQUEST_TYPES, Brief, normalize
from registry import Registry

LABEL = "request"
CLARIFICATION_LABEL = "needs-clarification"
WORK_LABEL = "request-work"
# Description and color of each label. Without a color, gh would pick a new one every time.
LABELS = {
    LABEL: ("A business request, described by its brief", "1d76db"),
    CLARIFICATION_LABEL: ("Too vague to assign tasks; a code owner should follow up", "d93f0b"),
    WORK_LABEL: ("One piece of work from an approved plan", "0e8a16"),
}
# Everything after this line of an issue is the brief, unchanged.
BRIEF_MARKER = "<!-- request-brief -->"


@dataclass(frozen=True)
class Draft:
    """An issue ready to be created."""

    title: str
    body: str
    labels: tuple[str, ...]


@dataclass(frozen=True)
class ExistingIssue:
    """An issue already on GitHub that carries the request label."""

    url: str
    body: str


def fingerprint_marker(text: str) -> str:
    """Build the hidden line that identifies a brief by its content."""
    digest = hashlib.sha256(normalize(text).encode()).hexdigest()
    return f"<!-- request-fingerprint: {digest} -->"


def needs_clarification(brief: Brief) -> bool:
    """Say whether too much is unknown for anyone to name the work.

    This is a fixed rule, not a judgment: the kind of request, its business area, what is needed,
    or everything about one of its types is unknown.
    """
    unknowns = brief.unknowns()
    if any(heading in unknowns for heading in (REQUEST_TYPES, BUSINESS_AREA, NEED)):
        return True
    return any(
        all(section.heading in unknowns for section in kind.sections()) for kind in brief.types()
    )


def list_gaps(brief: Brief) -> list[str]:
    """Describe everything that is not known, in the brief's order, whole sections or parts."""
    unknowns, partial = brief.unknowns(), brief.partial_gaps()
    gaps = []
    for heading in brief.sections:
        if heading in unknowns:
            gaps.append(f"{heading}: {unknowns[heading]}")
        elif heading in partial:
            gaps.append(f"{heading} (in part): {partial[heading]}")
    return gaps


def owners_to_ask(brief: Brief, registry: Registry) -> tuple[str, ...]:
    """Return who can clarify a brief: its domains' code owners, or else the platform's."""
    owners = [owner for slug in brief.domains() for owner in registry.domains[slug].code_owners]
    return tuple(dict.fromkeys(owners or registry.platform_owners))


def build_draft(brief: Brief, text: str, registry: Registry) -> Draft:
    """Build the issue for a brief.

    Args:
        brief: The brief, already validated.
        text: The text it was read from.
        registry: Parsed registries, which say who the code owners are.

    Returns:
        The issue's title, body and labels.
    """
    lines = [fingerprint_marker(text), ""]
    labels = [LABEL]
    if needs_clarification(brief):
        labels.append(CLARIFICATION_LABEL)
        lines += [
            f"**Needs clarification.** {' '.join(owners_to_ask(brief, registry))}: this request "
            "is too vague to assign tasks. Please settle the points below with the requester, or "
            "with their contact if the brief names one.",
            "",
        ]
    if gaps := list_gaps(brief):
        lines += ["**Not known yet**", "", *(f"- {gap}" for gap in gaps), ""]
    body = "\n".join([*lines, BRIEF_MARKER, "", normalize(text)])
    return Draft(brief.title, body, tuple(labels))


def read_brief(body: str) -> str:
    """Return the text of the brief that an issue's body holds, or nothing if it holds none."""
    _, found, text = body.partition(BRIEF_MARKER)
    return normalize(text) if found else ""


@dataclass(frozen=True)
class CurrentIssue:
    """A request issue as it is on GitHub, before its brief is updated."""

    number: int
    state: str
    labels: tuple[str, ...]
    body: str


@dataclass(frozen=True)
class Update:
    """What updating the brief of an issue changes, or why it cannot be updated."""

    title: str = ""
    body: str = ""
    add: tuple[str, ...] = ()
    remove: tuple[str, ...] = ()
    refusals: tuple[str, ...] = ()


def plan_update(
    issue: CurrentIssue,
    brief: Brief,
    text: str,
    registry: Registry,
    others: Sequence[ExistingIssue],
) -> Update:
    """Work out how an issue changes when its brief is replaced by another.

    The issue gets the title and body that creating it from the new brief would give, so an
    updated issue cannot differ from a new one. Only the clarification label follows the brief;
    any other label stays as people left it.

    Args:
        issue: The issue as it is.
        brief: The new brief, already validated.
        text: The text it was read from.
        registry: Parsed registries, which say who the code owners are.
        others: The other request issues, open or closed, to find the same brief elsewhere.

    Returns:
        The new title, body and label changes, or only the refusals.
    """
    where = f"issue #{issue.number}"
    refusals = []
    if issue.state != "OPEN":
        refusals.append(f"{where} is closed: reopen it to update its brief")
    if LABEL not in issue.labels:
        refusals.append(f"{where} has no '{LABEL}' label, so it is not a request")
    current = read_brief(issue.body)
    if not current.strip():
        refusals.append(f"{where} holds no brief to replace")
    elif current == normalize(text):
        refusals.append(f"{where} already holds this brief: there is nothing to update")
    elif duplicate := find_duplicate(text, others):
        refusals.append(f"another request already holds this brief: {duplicate.url}")
    if refusals:
        return Update(refusals=tuple(refusals))
    draft = build_draft(brief, text, registry)
    vague = CLARIFICATION_LABEL in draft.labels
    labeled = CLARIFICATION_LABEL in issue.labels
    return Update(
        draft.title,
        draft.body,
        (CLARIFICATION_LABEL,) if vague and not labeled else (),
        (CLARIFICATION_LABEL,) if labeled and not vague else (),
    )


def find_duplicate(text: str, issues: Sequence[ExistingIssue]) -> ExistingIssue | None:
    """Return the issue already made from this brief, or None."""
    marker = fingerprint_marker(text)
    return next((issue for issue in issues if marker in issue.body), None)
