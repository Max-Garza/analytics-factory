"""Tests for the check command."""

import sys
from collections.abc import Sequence
from pathlib import Path

import check
import pytest

GATES = (
    check.Gate("first", ("first",)),
    check.Gate("second", ("second",), ok_codes=(0, 5)),
)


def fake_runner(codes: dict[str, int]) -> check.Runner:
    """Build a runner that returns a chosen exit code for each module."""

    def run(command: Sequence[str], cwd: Path) -> int:
        assert command[:2] == (sys.executable, "-m")
        return codes.get(command[2], 0)

    return run


def test_reports_nothing_when_every_gate_passes(tmp_path: Path) -> None:
    """Accepted exit codes, not only zero, count as passing."""
    assert check.run_gates(GATES, tmp_path, fake_runner({"second": 5})) == []


def test_runs_every_gate_and_names_the_failures(tmp_path: Path) -> None:
    """A failure does not stop later gates from running."""
    runner = fake_runner({"first": 1, "second": 2})

    assert check.run_gates(GATES, tmp_path, runner) == ["first", "second"]


def test_passes_when_there_are_no_files_to_check(tmp_path: Path) -> None:
    """The real tools all succeed on a directory with no Python, SQL or YAML."""
    assert check.main(tmp_path, check.FILE_GATES) == 0


# tasks:begin
def test_the_pipeline_is_verified_last_as_a_script(tmp_path: Path) -> None:
    """The check command runs the pipeline script itself, not a module."""
    commands: list[Sequence[str]] = []

    def record(command: Sequence[str], cwd: Path) -> int:
        commands.append(command)
        return 0

    check.run_gates(check.GATES, tmp_path, record)

    assert commands[-1] == (sys.executable, "analytics-platform/scripts/pipeline.py", "verify")


# tasks:end
def test_fails_and_identifies_the_gate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A real violation makes the command unsuccessful and leaves the file alone."""
    source = b"import os\n"
    bad = tmp_path / "bad.py"
    bad.write_bytes(source)

    assert check.main(tmp_path, check.FILE_GATES) == 1
    assert "Failed gates: ruff lint" in capsys.readouterr().out
    assert bad.read_bytes() == source
