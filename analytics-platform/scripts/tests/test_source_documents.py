"""Tests for the source document command line, in a temporary git repository."""

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import notification
import operations
import pytest
import repository
import source_documents

LEAVE = "manuals/leave.md"
FORM = "manuals/forms/a.md"


@pytest.fixture
def repo(tmp_path: Path, make_files: Callable[..., dict]) -> Path:
    """A repository on disk where ``alpha`` and ``reports`` list documents."""
    files = make_files({LEAVE: "Ten days.\n", FORM: "Form.\n"})
    for path, slug, listed in (
        ("domains/registry.yml", "alpha", "manuals"),
        ("tasks/registry.yml", "reports", LEAVE),
    ):
        head, _, tail = files[path].partition(f"  {slug}:\n")
        files[path] = f"{head}  {slug}:\n    source_documents: [{listed}]\n{tail}"
    plan = operations.plan_sync(files)
    repository.apply_plan(operations.Plan({**files, **plan.writes}), tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    return tmp_path


def run(repo: Path, *args: str, gh: source_documents.Gh | None = None) -> int:
    """Run the command line against the temporary repository."""
    arguments = ["--root", str(repo), *args]
    return source_documents.main(arguments, gh) if gh else source_documents.main(arguments)


def record_all(repo: Path) -> None:
    """Record both entries, and store their content in git as a commit would."""
    assert run(repo, "record", "domains/alpha") == 0
    assert run(repo, "record", "tasks/reports") == 0
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)


def status(repo: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, dict[str, str]]:
    """Return what awaits review, by owner and path."""
    capsys.readouterr()
    assert run(repo, "status", "--json") == 0
    report = json.loads(capsys.readouterr().out)
    return {
        item["owner"]: {change["path"]: change["kind"] for change in item["changes"]}
        for item in report
    }


def test_record_then_edit_add_and_delete(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Each change is reported for every entry that lists the document."""
    assert status(repo, capsys) == {
        "domains/alpha": {FORM: "new", LEAVE: "new"},
        "tasks/reports": {LEAVE: "new"},
    }
    record_all(repo)
    assert status(repo, capsys) == {}
    assert run(repo, "status") == 0
    assert "Nothing awaits review." in capsys.readouterr().out

    (repo / LEAVE).write_bytes(b"Five days.\n")
    (repo / FORM).unlink()
    (repo / "manuals" / "new.md").write_text("New.\n", encoding="utf-8")

    assert status(repo, capsys) == {
        "domains/alpha": {FORM: "removed", LEAVE: "changed", "manuals/new.md": "new"},
        "tasks/reports": {LEAVE: "changed"},
    }


def test_line_endings_are_not_a_change(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A CRLF checkout matches the record."""
    record_all(repo)
    (repo / LEAVE).write_bytes(b"Ten days.\r\n")

    assert status(repo, capsys) == {}


def test_partial_record_leaves_the_rest(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Only the named document is recorded, and only for that owner."""
    assert run(repo, "record", "domains/alpha", LEAVE) == 0

    assert status(repo, capsys) == {
        "domains/alpha": {FORM: "new"},
        "tasks/reports": {LEAVE: "new"},
    }


def test_recording_a_removal_of_everything_removes_the_record(repo: Path) -> None:
    """No empty record is left behind."""
    record_all(repo)
    (repo / LEAVE).unlink()

    assert run(repo, "record", "tasks/reports") == 0
    assert not (repo / "tasks" / "reports" / "reviewed.yml").exists()
    assert run(repo, "record", "tasks/apps") == 0


def test_diff_shows_what_changed(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The reviewed version is read back from git."""
    record_all(repo)
    (repo / LEAVE).write_bytes(b"Five days.\n")
    (repo / "manuals" / "new.md").write_text("New.\n", encoding="utf-8")
    capsys.readouterr()

    assert run(repo, "diff", "domains/alpha") == 0
    out = capsys.readouterr().out
    assert "-Ten days.\n+Five days." in out
    assert "manuals/new.md: new; read it in full." in out


def test_diff_without_the_earlier_version(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A version that was never committed or added cannot be shown."""
    assert run(repo, "record", "tasks/reports") == 0
    (repo / LEAVE).write_bytes(b"Five days.\n")
    capsys.readouterr()

    assert run(repo, "diff", "tasks/reports") == 0
    assert f"{LEAVE}: changed; the reviewed version cannot be shown" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("status", "domains/nobody"), "is not domains/<slug>"),
        (("record", "tasks/reports", FORM), "is not a document of tasks/reports"),
    ],
)
def test_refusals(
    args: tuple[str, ...], expected: str, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Unknown names change nothing."""
    assert run(repo, *args) == 1
    assert expected in capsys.readouterr().err
    assert not list(repo.rglob("reviewed.yml"))


class FakeGh:
    """Stands in for ``gh``: answers the two reads and remembers every call."""

    def __init__(self, issues: list[dict] | None = None) -> None:
        """Start with the open issues the repository has."""
        self.issues = issues or []
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, args: list[str], body: str | None = None) -> str:
        """Record one command and answer it."""
        self.calls.append((list(args), body))
        if args[:2] == ["repo", "view"]:
            return '{"url": "https://example.test/r", "defaultBranchRef": {"name": "main"}}'
        if args[:2] == ["issue", "list"]:
            return json.dumps(self.issues)
        return ""

    def writes(self) -> list[str]:
        """Return the commands that changed something."""
        return [
            " ".join(args[:2])
            for args, _ in self.calls
            if args[:2] not in (["repo", "view"], ["issue", "list"])
        ]


def test_notify_only_previews_without_yes(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The preview shows the action and text, and writes nothing."""
    gh = FakeGh()

    assert run(repo, "notify", gh=gh) == 0

    out = capsys.readouterr().out
    assert "would create the issue" in out
    assert f"(https://example.test/r/blob/main/{LEAVE})" in out
    assert "Owners: @alpha-owner" in out
    assert "Owners: @platform" in out
    assert "Alpha Person" not in out
    assert "alpha@example.com" not in out
    assert "Ten days." not in out
    assert gh.writes() == []


def test_notify_creates_one_issue(repo: Path) -> None:
    """The label is made sure of first."""
    gh = FakeGh()

    assert run(repo, "notify", "--yes", gh=gh) == 0

    assert gh.writes() == ["label create", "issue create"]
    assert notification.MARKER in gh.calls[-1][1]


def test_notify_updates_then_closes(repo: Path) -> None:
    """A stale issue is edited with a comment, and closed once all is reviewed."""
    gh = FakeGh([{"number": 4, "body": notification.MARKER}])
    assert run(repo, "notify", "--yes", gh=gh) == 0
    assert gh.writes() == ["issue comment", "issue edit"]

    record_all(repo)
    gh = FakeGh([{"number": 4, "body": notification.MARKER}])
    assert run(repo, "notify", "--yes", gh=gh) == 0
    assert gh.writes() == ["issue close"]


def test_notify_stops_before_gh_on_an_invalid_record(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Issues are left as they are."""
    (repo / "tasks" / "reports" / "reviewed.yml").write_text("- a\n", encoding="utf-8")
    gh = FakeGh()

    assert run(repo, "notify", "--yes", gh=gh) == 1

    assert gh.calls == []
    assert "tasks/reports/reviewed.yml" in capsys.readouterr().err


def test_a_gh_failure_is_reported(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The job fails with the reason."""

    def gh(args: list[str], body: str | None = None) -> str:
        raise subprocess.CalledProcessError(1, ["gh", *args], stderr="not signed in")

    assert run(repo, "notify", gh=gh) == 1
    assert "gh failed: not signed in" in capsys.readouterr().err
