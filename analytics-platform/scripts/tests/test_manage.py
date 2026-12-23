"""Tests for the command line against a real temporary git repository."""

import subprocess
from collections.abc import Callable
from pathlib import Path

import manage
import pytest

ONBOARD_BETA = (
    *("domain", "onboard", "beta"),
    *("--name", "Beta"),
    *("--description", "Second"),
    *("--business-owner", "Lead", "Beta Person", "beta@example.com"),
    *("--code-owner", "@beta"),
)


def git(root: Path, *args: str) -> None:
    """Run git in the temporary repository."""
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, make_files: Callable[..., dict]) -> Path:
    """A synced, committed copy of the made-up repository."""
    for name, text in make_files({".gitignore": "*.local\n"}).items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    git(tmp_path, "init")
    assert manage.main(["--root", str(tmp_path), "sync"]) == 0
    git(tmp_path, "add", "-A")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "x")
    return tmp_path


def run(repo: Path, *args: str) -> int:
    """Run one command against the temporary repository."""
    return manage.main(["--root", str(repo), *args])


def contents(root: Path) -> dict[str, bytes]:
    """Read every file outside git's own folder."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def test_validate_exit_codes(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Success is 0; problems are listed and exit 1."""
    assert run(repo, "validate") == 0

    (repo / "reports" / "beta").mkdir()
    (repo / "reports" / "beta" / "x.sql").write_text("select 1;\n", encoding="utf-8")

    assert run(repo, "validate") == 1
    assert "reports/beta/: not a registered domain" in capsys.readouterr().out


def test_sync_and_codeowners_repair_the_repository(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Both restore what is missing, and say when there is nothing to do."""
    before = contents(repo)
    (repo / "reports" / "alpha" / "README.md").unlink()
    (repo / ".github" / "CODEOWNERS").write_text("stale\n", encoding="utf-8")

    assert run(repo, "sync") == 0
    assert contents(repo) == before
    assert run(repo, "codeowners") == 0
    assert "Nothing to change." in capsys.readouterr().out


def test_onboard_then_delete_a_domain(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Delete previews first and applies only with --yes."""
    before = contents(repo)
    assert run(repo, *ONBOARD_BETA) == 0
    assert run(repo, "validate") == 0
    after = contents(repo)

    assert run(repo, "domain", "delete", "beta") == 0
    assert contents(repo) == after
    assert "Run again with --yes" in capsys.readouterr().out

    assert run(repo, "domain", "delete", "beta", "--yes") == 0
    assert contents(repo) == before
    assert not (repo / "domains" / "beta").exists()


def test_preview_marks_files_git_cannot_restore(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Edited, new and ignored files are flagged; committed ones are not."""
    (repo / "reports" / "alpha" / "README.md").write_text("edited\n", encoding="utf-8")
    (repo / "reports" / "alpha" / "new.sql").write_text("select 1;\n", encoding="utf-8")
    (repo / "reports" / "alpha" / "data.local").write_text("x", encoding="utf-8")

    assert run(repo, "domain", "delete", "alpha") == 0
    lines = capsys.readouterr().out.splitlines()

    for name in ("README.md", "new.sql", "data.local"):
        assert f"  reports/alpha/{name}  (cannot be restored from git)" in lines
    assert "  domains/alpha/README.md" in lines


def test_refusals_change_nothing(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A refused command exits 1, explains why and writes nothing."""
    (repo / "reports" / "beta").mkdir()
    (repo / "reports" / "beta" / "data.local").write_text("x", encoding="utf-8")
    before = contents(repo)

    assert run(repo, *ONBOARD_BETA) == 1
    assert run(repo, "domain", "delete", "master", "--yes") == 1
    assert run(repo, "task", "onboard", "loads", "--description", "Again", "--track", "ad_hoc") == 1

    assert contents(repo) == before
    errors = capsys.readouterr().err
    assert "reports/beta/ already has content" in errors
    assert "reserved" in errors


def test_task_commands(repo: Path) -> None:
    """A task can be added without domain folders and removed again."""
    before = contents(repo)

    onboard = ("task", "onboard", "exports", "--description", "Out.", "--track", "ad_hoc")
    onboard = (*onboard, "--domain-folders")
    assert run(repo, *onboard) == 0
    assert run(repo, "validate") == 0
    assert not (repo / "exports" / "alpha").exists()
    assert run(repo, "task", "delete", "exports", "--yes") == 0
    assert contents(repo) == before


def test_clear_demo_previews_then_applies(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Nothing changes without --yes; ignored data is flagged, then removed with the demo."""
    onboard = ("domain", "onboard", "hr", "--name", "People", "--description", "Demo")
    owners = ("--business-owner", "Lead", "A Person", "a@example.com", "--code-owner", "@people")
    assert run(repo, *onboard, *owners) == 0
    (repo / "data").mkdir()
    (repo / "data" / "rows.local").write_text("x", encoding="utf-8")
    before = contents(repo)
    capsys.readouterr()

    assert run(repo, "demo", "clear") == 0
    assert contents(repo) == before
    assert "  data/rows.local  (cannot be restored from git)" in capsys.readouterr().out

    assert run(repo, "demo", "clear", "--yes") == 0
    assert run(repo, "validate") == 0
    assert not (repo / "data").exists()
    assert not (repo / "domains" / "hr").exists()
    assert (repo / "reports" / "master" / "README.md").is_file()
    assert run(repo, "demo", "clear", "--yes") == 1


def test_clear_demo_with_tasks_previews_then_applies(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The option reaches the larger plan, changes nothing without --yes and says what is next."""
    onboard = ("domain", "onboard", "hr", "--name", "People", "--description", "Demo")
    owners = ("--business-owner", "Lead", "A Person", "a@example.com", "--code-owner", "@people")
    assert run(repo, *onboard, *owners) == 0
    before = contents(repo)

    assert run(repo, "demo", "clear", "--tasks", "--yes") == 1
    assert contents(repo) == before
    assert "'alpha' is registered" in capsys.readouterr().err

    assert run(repo, "domain", "delete", "alpha", "--yes") == 0
    before = contents(repo)
    capsys.readouterr()
    assert run(repo, "demo", "clear", "--tasks") == 0
    assert contents(repo) == before
    preview = capsys.readouterr().out
    assert "  reports/README.md" in preview
    assert "uv lock" not in preview

    assert run(repo, "demo", "clear", "--tasks", "--yes") == 0
    assert "uv lock" in capsys.readouterr().out
    assert run(repo, "validate") == 0
    assert not (repo / "reports").exists()


def test_reports_a_git_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Outside a git repository the failure is explicit."""
    assert manage.main(["--root", str(tmp_path), "validate"]) == 1
    assert "git failed" in capsys.readouterr().err


def test_task_delete_keeps_the_workspace_resolvable(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The preview names the project file, and uv still resolves after applying."""
    project = '[project]\nname = "{}"\nversion = "0"\nrequires-python = ">=3.12"\n'
    onboard = ("task", "onboard", "exports", "--description", "Out.", "--track", "ad_hoc")
    onboard = (*onboard, "--domain-folders")
    assert run(repo, *onboard) == 0
    files = {
        "exports/pyproject.toml": project.format("exports") + "[tool.uv]\npackage = false\n",
        "pyproject.toml": project.format("workspace")
        + '[tool.uv.workspace]\nmembers = ["exports"]\n'
        + "[tool.uv.sources]\nexports = { workspace = true }\n"
        + '[dependency-groups]\ndev = ["exports"]\n',
    }
    for name, text in files.items():
        (repo / name).write_text(text, encoding="utf-8", newline="\n")
    capsys.readouterr()

    assert run(repo, "task", "delete", "exports") == 0
    assert "Would write pyproject.toml" in capsys.readouterr().out

    assert run(repo, "task", "delete", "exports", "--yes") == 0
    assert "exports" not in (repo / "pyproject.toml").read_text(encoding="utf-8")
    subprocess.run(["uv", "lock", "--offline"], cwd=repo, check=True, capture_output=True)


def test_onboarding_with_a_bad_email_changes_nothing(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The refusal names the value."""
    before = contents(repo)
    bad = ["beta" if value == "beta@example.com" else value for value in ONBOARD_BETA]

    assert run(repo, *bad) == 1

    assert contents(repo) == before
    assert "'beta' is not an email address" in capsys.readouterr().err


def test_task_onboarding_without_a_track_changes_nothing(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The command line refuses before reading the repository and names the choices."""
    before = contents(repo)

    with pytest.raises(SystemExit) as exited:
        run(repo, "task", "onboard", "exports", "--description", "Out.")

    assert exited.value.code == 2
    assert contents(repo) == before
    assert "--track" in capsys.readouterr().err


def test_onboarded_task_records_its_track(repo: Path) -> None:
    """The new registry entry has the track given."""
    assert (
        run(repo, "task", "onboard", "exports", "--description", "Out.", "--track", "ad_hoc") == 0
    )

    registry = (repo / "tasks" / "registry.yml").read_text(encoding="utf-8")
    assert "  exports:\n    track: ad_hoc\n" in registry
    assert run(repo, "validate") == 0
