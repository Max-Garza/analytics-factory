"""Tests for turning briefs into issues: the decisions, then the command line."""

import json
import re
import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path

import briefs
import pytest
import request_issue
from analytics_core import find_repo_root
from brief_format import validate_brief
from registry import Registry, parse_registry

BRIEF = """\
# Why are people leaving?

## Requester
Name: Riley Sample

## Request types
- Answer a question
- Get a list

## Business area
- alpha

## Decision or action it supports
Whether to extend onboarding.

## Why it matters
Hiring costs, and the goal of keeping new employees.

## If it is wrong
Onboarding is extended for the wrong offices.

## What is needed
The reasons, and who left.

## Included and excluded
Everyone but contractors.

## Time period
2026

## Expected or trusted figure
No figure to compare with.

## Deadline
No deadline

## Answer a question: comparisons
Between offices.

## Answer a question: current thinking
No idea yet.

## Get a list: who or what is on it
One line per person who left.

## Get a list: details
Office and month.

## Get a list: use
Calls to former staff.
"""


def unknown(*headings: str) -> str:
    """Return the brief with some sections recorded as unknown."""
    text = BRIEF
    for heading in headings:
        pattern = rf"(## {re.escape(heading)}\n).*?(?=\n## |\Z)"
        text, count = re.subn(pattern, r"\1Unknown: not sure\n", text, flags=re.DOTALL)
        assert count == 1
    return text


def draft(text: str, registry: Registry) -> request_issue.Draft:
    """Build the issue for a brief that must be valid."""
    brief, problems = validate_brief(text, registry)
    assert problems == []
    return request_issue.build_draft(brief, text, registry)


@pytest.fixture
def registry(snapshot: dict[str, str]) -> Registry:
    """The made-up repository's registry."""
    return parse_registry(snapshot)[0]


def test_complete_brief_has_no_gaps_and_mentions_nobody(registry: Registry) -> None:
    """It says no more than the brief does."""
    result = draft(BRIEF, registry)

    assert result.title == "Why are people leaving?"
    assert result.labels == ("request",)
    assert "Not known yet" not in result.body
    assert "@" not in result.body


def test_brief_can_be_read_back(registry: Registry) -> None:
    """Later steps read the brief from the issue, also after an edit in the browser."""
    body = draft(unknown("What is needed"), registry).body

    assert request_issue.read_brief(body) == unknown("What is needed")
    assert request_issue.read_brief(body.replace("\n", "\r\n")) == unknown("What is needed")
    assert request_issue.read_brief("Something else.") == ""


def test_other_gaps_are_listed_without_calling_anyone(registry: Registry) -> None:
    """An unknown deadline does not stop anyone from planning."""
    result = draft(unknown("Deadline", "Get a list: use"), registry)

    assert result.labels == ("request",)
    assert "- Deadline: not sure\n- Get a list: use: not sure\n" in result.body
    assert "@" not in result.body


def test_unknown_stakes_do_not_call_anyone(registry: Registry) -> None:
    """The work can be planned before anyone knows what it is worth."""
    result = draft(unknown("Why it matters", "If it is wrong"), registry)

    assert result.labels == ("request",)
    assert "- Why it matters: not sure\n- If it is wrong: not sure\n" in result.body
    assert "@" not in result.body


def test_partial_gaps_are_listed_in_order_without_calling_anyone(registry: Registry) -> None:
    """They would otherwise be buried in the text, but there is enough to plan from."""
    text = unknown("Deadline").replace("\n2026\n", "\n2026. Not known: which months.\n")
    result = draft(text, registry)

    assert result.labels == ("request",)
    assert "- Time period (in part): which months.\n- Deadline: not sure\n" in result.body
    assert "@" not in result.body


@pytest.mark.parametrize(
    "headings",
    [
        ("What is needed",),
        ("Business area",),
        ("Answer a question: comparisons", "Answer a question: current thinking"),
    ],
)
def test_vague_briefs_need_clarification(headings: tuple[str, ...], registry: Registry) -> None:
    """Each part of the rule is enough on its own."""
    result = draft(unknown(*headings), registry)

    assert result.labels == ("request", "needs-clarification")
    owner = "@platform" if headings == ("Business area",) else "@alpha-owner"
    assert re.findall(r"@[\w-]+", result.body) == [owner]
    assert all(f"- {heading}: not sure" in result.body for heading in headings)


def test_unknown_request_types_need_clarification(registry: Registry) -> None:
    """Such a brief has no questions of its own."""
    text = unknown("Request types")
    text = text[: text.index("## Answer a question: comparisons")]

    assert "needs-clarification" in draft(text, registry).labels


def test_owners_of_several_domains_are_mentioned_once(registry: Registry) -> None:
    """The same person may own both."""
    text = unknown("What is needed").replace("- alpha\n", "- alpha\n- master\n")
    assert "@alpha-owner @master-owner:" in draft(text, registry).body

    shared = dict(registry.domains)
    shared["master"] = shared["alpha"]
    same = Registry(registry.platform_owners, shared, registry.tasks)
    assert draft(text, same).body.count("@") == 1


@pytest.fixture
def root(tmp_path: Path, snapshot: dict[str, str]) -> Path:
    """A folder holding the made-up registries and one brief."""
    for name in ("domains/registry.yml", "tasks/registry.yml"):
        (tmp_path / name).parent.mkdir()
        (tmp_path / name).write_text(snapshot[name], encoding="utf-8")
    (tmp_path / "brief.md").write_text(BRIEF, encoding="utf-8")
    return tmp_path


class FakeGh:
    """Stands in for ``gh``: keeps issues and records what was asked of it."""

    def __init__(self) -> None:
        """Start without issues."""
        self.calls: list[list[str]] = []
        self.issues: list[dict] = []

    def __call__(self, args: Sequence[str], body: str | None) -> str:
        """Answer one command."""
        self.calls.append(list(args))
        if args[:2] == ["issue", "list"]:
            assert args[args.index("--state") + 1] == "all"
            return json.dumps(self.issues)
        if args[:2] == ["issue", "create"]:
            self.issues.append({"url": f"https://issues/{len(self.issues) + 1}", "body": body})
            return self.issues[-1]["url"] + "\n"
        return ""


def forbidden(args: Sequence[str], body: str | None) -> str:
    """Fail if GitHub is called at all."""
    raise AssertionError(args)


def run(root: Path, *args: str, gh: briefs.Gh = forbidden) -> int:
    """Run the command line, naming files relative to the folder."""
    words = [str(root / arg) if arg.endswith(".md") else arg for arg in args]
    return briefs.main(["--root", str(root), *words], gh)


def test_validate_reports_each_file(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """One bad file fails the run without hiding the others."""
    assert run(root, "validate", "brief.md") == 0
    (root / "vague.md").write_text(unknown("Deadline"), encoding="utf-8")
    (root / "bad.md").write_text(BRIEF.replace("No deadline", "soon"), encoding="utf-8")
    (root / "binary.md").write_bytes(b"\xff\xfe\x00")

    assert run(root, "validate", "bad.md", "absent.md", "binary.md", "vague.md", "brief.md") == 1

    out = capsys.readouterr().out
    assert "bad.md: 1 problem(s)" in out
    assert "there is no such file" in out
    assert "cannot be read as text" in out
    assert "vague.md: valid\n  not known yet: Deadline: not sure" in out
    assert "brief.md: valid" in out


def test_preview_calls_nothing(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """It works without GitHub and warns that the issue is public."""
    assert run(root, "issue", "brief.md") == 0

    out = capsys.readouterr().out
    assert "Title: Why are people leaving?\nLabels: request\n" in out
    assert "nothing was created" in out
    assert "public" in out


def test_issue_is_created_once(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The same brief is refused, whatever its line endings; an edited one is a new request."""
    gh = FakeGh()
    (root / "brief.md").write_text(unknown("What is needed"), encoding="utf-8")

    assert run(root, "issue", "brief.md", "--yes", gh=gh) == 0
    assert "Created https://issues/1" in capsys.readouterr().out
    created = gh.calls[-1]
    assert created[created.index("--title") + 1] == "Why are people leaving?"
    assert [created[i + 1] for i, word in enumerate(created) if word == "--label"] == [
        "request",
        "needs-clarification",
    ]
    assert [call[2] for call in gh.calls if call[:2] == ["label", "create"]] == [
        "request",
        "needs-clarification",
    ]

    (root / "brief.md").write_bytes(unknown("What is needed").replace("\n", "\r\n").encode())
    assert run(root, "issue", "brief.md", "--yes", gh=gh) == 1
    assert "already has an issue: https://issues/1" in capsys.readouterr().err

    (root / "brief.md").write_text(BRIEF, encoding="utf-8")
    assert run(root, "issue", "brief.md", "--yes", gh=gh) == 0
    assert len(gh.issues) == 2


def test_invalid_brief_is_refused(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """GitHub is not even asked."""
    (root / "brief.md").write_text(BRIEF.replace("- alpha", "- nothing"), encoding="utf-8")

    assert run(root, "issue", "brief.md", "--yes") == 1
    assert "'nothing' is not a business area" in capsys.readouterr().err


def test_broken_registry_is_refused(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A brief cannot be checked against it."""
    (root / "domains/registry.yml").unlink()

    assert run(root, "validate", "brief.md") == 1
    assert "domains/registry.yml: file is missing" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (FileNotFoundError("gh"), "needs the gh CLI"),
        (subprocess.CalledProcessError(4, ["gh"], stderr="not logged in\n"), "not logged in"),
    ],
)
def test_gh_failures_are_reported(
    error: Exception, expected: str, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The message says what to do, and the brief is untouched."""

    def broken(args: Sequence[str], body: str | None) -> str:
        raise error

    assert run(root, "issue", "brief.md", "--yes", gh=broken) == 1
    assert expected in capsys.readouterr().err
    assert (root / "brief.md").read_text(encoding="utf-8") == BRIEF


def test_documented_commands_are_accepted() -> None:
    """The platform README quotes commands the script has."""
    readme = find_repo_root(Path(__file__)) / "analytics-platform" / "README.md"
    lines = [
        shlex.split(line)
        for line in readme.read_text(encoding="utf-8").splitlines()
        if line.startswith("uv run") and "briefs.py" in line
    ]

    assert len(lines) == 3
    for words in lines:
        briefs.build_parser().parse_args(words[4:])
