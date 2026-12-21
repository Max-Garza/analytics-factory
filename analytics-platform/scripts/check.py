"""Run every quality gate without modifying source files.

Usage: ``uv run python analytics-platform/scripts/check.py``

Local hooks and CI both call this script, so add new gates here and nowhere else.
"""

import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from analytics_core import find_repo_root

PYTEST_NO_TESTS_COLLECTED = 5


@dataclass(frozen=True)
class Gate:
    """One quality gate: what to give Python to run it and the exit codes that pass."""

    name: str
    args: tuple[str, ...]
    ok_codes: tuple[int, ...] = (0,)
    # What goes before the arguments: run them as a module, or as a script when empty.
    python_options: tuple[str, ...] = ("-m",)


# Gates that look only at the files they are run over.
FILE_GATES = (
    Gate("ruff lint", ("ruff", "check", "--no-fix", ".")),
    Gate("ruff format", ("ruff", "format", "--check", ".")),
    Gate("sqlfluff", ("sqlfluff", "lint", ".")),
    Gate("yamllint", ("yamllint", "--strict", ".")),
    Gate("pytest", ("pytest",), ok_codes=(0, PYTEST_NO_TESTS_COLLECTED)),
)
GATES = FILE_GATES
# tasks:begin
# Last, as it takes longest. It needs Node.js as well as Python.
PIPELINE_GATE = Gate(
    "pipeline", ("analytics-platform/scripts/pipeline.py", "verify"), python_options=()
)
GATES = (*FILE_GATES, PIPELINE_GATE)
# tasks:end

Runner = Callable[[Sequence[str], Path], int]


def run_command(command: Sequence[str], cwd: Path) -> int:
    """Run a command, streaming its output, and return its exit code."""
    return subprocess.run(command, cwd=cwd, check=False).returncode


def run_gates(gates: Sequence[Gate], root: Path, runner: Runner = run_command) -> list[str]:
    """Run all gates, even after one fails, so every problem is reported at once.

    Args:
        gates: Gates to run, in order.
        root: Directory to run them in.
        runner: Executes one command and returns its exit code.

    Returns:
        The names of the gates that failed.
    """
    failed = []
    for gate in gates:
        print(f"== {gate.name}", flush=True)
        if runner((sys.executable, *gate.python_options, *gate.args), root) not in gate.ok_codes:
            failed.append(gate.name)
    return failed


def main(root: Path | None = None, gates: Sequence[Gate] = GATES) -> int:
    """Run every gate and report the result.

    Args:
        root: Directory to check. Defaults to the repository root.
        gates: Gates to run.

    Returns:
        0 if every gate passed, otherwise 1.
    """
    failed = run_gates(gates, root or find_repo_root(Path(__file__)))
    if failed:
        print(f"\nFailed gates: {', '.join(failed)}")
        return 1
    print("\nAll gates passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
