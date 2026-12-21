"""Tests for the issue's text and the choice of what to do with it."""

import pytest
from documents import Change
from notification import MARKER, Action, Finding, Issue, build_body, build_title, decide

FINDINGS = [
    Finding("domains/alpha", ("@one", "@two"), (Change("manuals/a b.md", "changed"),)),
    Finding(
        "tasks/reports",
        ("@platform",),
        (Change("manuals/a b.md", "changed"), Change("manuals/old.md", "removed")),
    ),
]
URL = "https://example.test/r/blob/main"


def test_body_lists_each_entry_with_owners_and_commands() -> None:
    """Links are encoded, and a removed document has none."""
    body = build_body(FINDINGS, URL)

    assert body.startswith(MARKER)
    assert "Owners: @one @two" in body
    assert f"- changed: [`manuals/a b.md`]({URL}/manuals/a%20b.md)" in body
    assert "- removed: `manuals/old.md`\n" in body
    assert "source_documents.py diff tasks/reports" in body
    assert "source_documents.py record domains/alpha" in body
    assert body == build_body(FINDINGS, URL)


@pytest.mark.parametrize(
    ("owner", "command"),
    [
        ("domains/alpha", "/platform:domain-sync alpha"),
        ("tasks/reports", "/platform:task-sync reports"),
    ],
)
def test_body_names_the_skill_for_each_entry(owner: str, command: str) -> None:
    """A domain and a task are reviewed with different skills, named in their own section."""
    sections = build_body(FINDINGS, URL).split("\n## ")

    [section] = [part for part in sections if part.startswith(f"`{owner}`")]

    assert f"`{command}`" in section


def test_title_counts_each_document_once() -> None:
    """Two entries listing one document is still one document."""
    assert build_title(FINDINGS) == "Source documents awaiting review: 2"


OWN = f"{MARKER}\nold"


@pytest.mark.parametrize(
    ("body", "issues", "expected"),
    [
        (None, [], Action("none")),
        ("new", [], Action("create")),
        (OWN, [Issue(3, OWN.replace("\n", "\r\n"))], Action("none", 3)),
        (f"{MARKER}\nnew", [Issue(3, OWN)], Action("update", 3)),
        (None, [Issue(3, OWN)], Action("close", 3)),
        (None, [Issue(3, "by hand")], Action("none")),
        ("new", [Issue(3, "by hand")], Action("create")),
        (None, [Issue(9, OWN), Issue(3, OWN)], Action("close", 3)),
    ],
)
def test_decide(body: str | None, issues: list[Issue], expected: Action) -> None:
    """One issue of the job's own is kept; others are left alone."""
    assert decide(body, issues) == expected
