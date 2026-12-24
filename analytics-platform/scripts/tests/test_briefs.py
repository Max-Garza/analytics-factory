"""Tests for turning briefs into issues: the decisions, then the command line."""

import json
import re
import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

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


def current(
    text: str, registry: Registry, labels: Sequence[str] = (), state: str = "OPEN"
) -> request_issue.CurrentIssue:
    """An issue created from a brief, with its labels unless others are given."""
    made = draft(text, registry)
    return request_issue.CurrentIssue(12, state, tuple(labels or made.labels), made.body)


def updated(
    issue: request_issue.CurrentIssue,
    text: str,
    registry: Registry,
    others: Sequence[request_issue.ExistingIssue] = (),
) -> request_issue.Update:
    """Work out the update of an issue to a brief that must be valid."""
    brief, problems = validate_brief(text, registry)
    assert problems == []
    return request_issue.plan_update(issue, brief, text, registry, others)


def test_a_settled_brief_removes_the_label_and_the_note(registry: Registry) -> None:
    """The issue reads as if it had been created from the new brief."""
    issue = current(unknown("What is needed"), registry)
    assert issue.labels == ("request", "needs-clarification")

    update = updated(issue, BRIEF, registry)

    assert update.refusals == ()
    assert (update.title, update.body) == (
        draft(BRIEF, registry).title,
        draft(BRIEF, registry).body,
    )
    assert (update.add, update.remove) == ((), ("needs-clarification",))
    assert "Needs clarification" not in update.body


def test_a_brief_still_too_vague_keeps_the_label(registry: Registry) -> None:
    """The note lists what is still not known."""
    issue = current(unknown("What is needed", "Deadline"), registry)

    update = updated(issue, unknown("What is needed"), registry)

    assert (update.add, update.remove) == ((), ())
    assert "**Needs clarification.** @alpha-owner" in update.body
    assert "- What is needed: not sure" in update.body
    assert "- Deadline" not in update.body


def test_a_brief_that_becomes_vague_gets_the_label(registry: Registry) -> None:
    """Without a business area, the platform owners are asked; other labels stay."""
    issue = current(BRIEF, registry, labels=("request", "mine"))

    update = updated(issue, unknown("Business area"), registry)

    assert (update.add, update.remove) == (("needs-clarification",), ())
    assert "**Needs clarification.** @platform:" in update.body


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"state": "CLOSED"}, "issue #12 is closed: reopen it"),
        ({"labels": ("needs-clarification",)}, "issue #12 has no 'request' label"),
        ({"body": "No brief here."}, "issue #12 holds no brief to replace"),
        ({"body": None}, "already holds this brief: there is nothing to update"),
    ],
)
def test_updates_that_are_refused(change: dict, reason: str, registry: Registry) -> None:
    """Each says why, and nothing else is worked out."""
    issue = current(unknown("What is needed"), registry)
    if change.get("body", "") is None:
        change = {"body": draft(BRIEF, registry).body}
    issue = request_issue.CurrentIssue(
        12,
        change.get("state", issue.state),
        change.get("labels", issue.labels),
        change.get("body", issue.body),
    )

    update = updated(issue, BRIEF, registry)

    assert reason in update.refusals[0]
    assert (update.title, update.body, update.add, update.remove) == ("", "", (), ())


def test_a_brief_another_request_holds_is_refused(registry: Registry) -> None:
    """Open or closed, it would be the same request twice."""
    other = request_issue.ExistingIssue("https://issues/7", draft(BRIEF, registry).body)

    update = updated(current(unknown("What is needed"), registry), BRIEF, registry, [other])

    assert update.refusals == ("another request already holds this brief: https://issues/7",)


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
    return briefs.main(["--root", str(root), *words], gh, lambda folder: "owner/demo")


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
    """It works without GitHub, names the repository and warns that the issue is public."""
    assert run(root, "issue", "brief.md") == 0

    out = capsys.readouterr().out
    assert "Repository: owner/demo\nTitle: Why are people leaving?\nLabels: request\n" in out
    assert "--yes to create it in owner/demo" in out
    assert "nothing was created" in out
    assert "public" in out


def test_unclear_repository_refuses(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """With no repository settled, even the preview stops, so nothing is shown as going anywhere."""

    def unclear(folder: Path) -> str:
        raise briefs.RefusedError(["this checkout's remotes name 2 repositories"])

    words = ["--root", str(root), "issue", str(root / "brief.md")]
    assert briefs.main(words, forbidden, unclear) == 1
    assert "no issue was created:\n  this checkout's remotes name 2" in capsys.readouterr().err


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


@pytest.fixture
def vague(root: Path, fake_github: type) -> Any:
    """GitHub holding issue 1, created by the command from a brief too vague to plan."""
    gh = fake_github()
    (root / "vague.md").write_text(unknown("What is needed"), encoding="utf-8")
    assert run(root, "issue", "vague.md", "--yes", gh=gh) == 0
    gh.changes.clear()
    return gh


def test_a_brief_is_fetched_as_the_issue_holds_it(
    root: Path, vague: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without the gaps or the note, and never over an existing file."""
    assert run(root, "fetch", "1", "fetched.md", gh=vague) == 0

    assert (root / "fetched.md").read_text(encoding="utf-8") == unknown("What is needed")
    assert "Wrote the brief of issue #1" in capsys.readouterr().out

    (root / "fetched.md").write_text("Mine.", encoding="utf-8")
    assert run(root, "fetch", "1", "fetched.md", gh=vague) == 1
    assert "fetched.md already exists" in capsys.readouterr().err
    assert (root / "fetched.md").read_text(encoding="utf-8") == "Mine."
    assert vague.changes == []


def test_an_issue_without_a_brief_cannot_be_fetched(
    root: Path, fake_github: type, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing is written."""
    gh = fake_github({"number": 3, "title": "T", "body": "Hello.", "state": "OPEN", "labels": []})

    assert run(root, "fetch", "3", "fetched.md", gh=gh) == 1

    assert "issue #3 holds no brief" in capsys.readouterr().err
    assert not (root / "fetched.md").exists()


def test_the_update_preview_changes_nothing(
    root: Path, vague: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """It shows the new title and label changes, and asks nothing of GitHub but to read."""
    capsys.readouterr()

    assert run(root, "update", "1", "brief.md", gh=vague) == 0

    out = capsys.readouterr().out
    assert "Title: Why are people leaving?\nLabels: remove needs-clarification\n" in out
    assert "Preview only: nothing was changed" in out
    assert vague.changes == []


def test_an_update_changes_the_issue_in_one_edit(
    root: Path, vague: Any, registry: Registry, capsys: pytest.CaptureFixture[str]
) -> None:
    """The issue then reads as if it had been created from the new brief."""
    capsys.readouterr()

    assert run(root, "update", "1", "brief.md", "--yes", gh=vague) == 0

    assert capsys.readouterr().out == (
        "Updated https://github.com/o/r/issues/1 (remove needs-clarification)\n"
    )
    assert [words[:3] for words in vague.changes] == [["issue", "edit", "1"]]
    issue = vague.issues[1]
    assert issue["body"] == draft(BRIEF, registry).body
    assert vague.label_names(issue) == ["request"]


def test_an_invalid_update_is_refused(
    root: Path, vague: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its problems are listed, and GitHub is not asked."""
    (root / "brief.md").write_text(BRIEF.replace("- alpha", "- nothing"), encoding="utf-8")

    assert run(root, "update", "1", "brief.md", "--yes") == 1

    err = capsys.readouterr().err
    assert "Refused; nothing was changed:" in err and "'nothing' is not a business area" in err


def test_an_update_without_gh_is_reported(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Without a stack trace."""

    def missing(args: Sequence[str], body: str | None) -> str:
        raise FileNotFoundError("gh")

    assert run(root, "update", "1", "brief.md", "--yes", gh=missing) == 1
    assert "needs the gh CLI" in capsys.readouterr().err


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

    assert len(lines) == 6
    for words in lines:
        briefs.build_parser().parse_args(words[4:])


def sub_issue(number: int, item: str, state: str = "OPEN", request: int = 1) -> dict:
    """A sub-issue of a request, as creation leaves it."""
    marker = f"<!-- request-work: {request}/{item} {'0' * 64} -->"
    return {
        "number": number,
        "title": item,
        "body": f"Part of #{request}.\n\n{marker}\n",
        "state": state,
        "labels": [{"name": "request-work"}],
        "comments": [],
        "parent": request,
    }


@pytest.mark.parametrize(
    ("work", "named"),
    [
        ([("OPEN", 1), ("CLOSED", 1), ("OPEN", 1), ("OPEN", 9)], "Open sub-issues #2, #4 still"),
        ([("CLOSED", 1)], ""),
        ([], ""),
    ],
)
def test_an_update_names_the_sub_issues_it_leaves(
    work: list[tuple[str, int]],
    named: str,
    root: Path,
    vague: Any,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Open ones of this request only, in the preview and after; none is changed."""
    for number, (state, request) in enumerate(work, start=2):
        vague.issues[number] = sub_issue(number, f"item-{number}", state, request)
    before = {number: dict(item) for number, item in vague.issues.items() if number != 1}
    capsys.readouterr()

    assert run(root, "update", "1", "brief.md", gh=vague) == 0
    preview = capsys.readouterr().out
    assert run(root, "update", "1", "brief.md", "--yes", gh=vague) == 0
    after = capsys.readouterr().out

    for out in (preview, after):
        assert (named in out) if named else ("sub-issue" not in out)
    assert [words[:3] for words in vague.changes] == [["issue", "edit", "1"]]
    assert {number: vague.issues[number] for number in before} == before
