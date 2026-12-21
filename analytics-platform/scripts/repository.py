"""Read the repository and apply plans to it: the only module here that touches disk or git."""

import shutil
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from operations import Plan

Git = Callable[[Sequence[str], Path], str]


def run_git(args: Sequence[str], root: Path) -> str:
    """Run a git command in the repository and return its output."""
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, encoding="utf-8", check=True
    )
    return result.stdout


def read_snapshot(root: Path, git: Git = run_git) -> dict[str, str]:
    """Read every file that is tracked, or new and not ignored.

    Ignored files are left out so that virtual environments and local notes are never
    validated or searched.

    Args:
        root: Repository root.
        git: Runs one git command.

    Returns:
        Content by repository-relative POSIX path. Files that are not UTF-8 text are empty.
    """
    listed = git(["ls-files", "-z", "--cached", "--others", "--exclude-standard"], root)
    files = {}
    for name in listed.split("\0"):
        # The index still lists files that have been deleted but not yet staged.
        if name and (root / name).is_file():
            try:
                files[name] = (root / name).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                files[name] = ""
    return files


def has_files(root: Path, folder: str) -> bool:
    """Say whether a folder holds any file, ignored ones included."""
    return any(path.is_file() for path in (root / folder).rglob("*"))


def files_to_remove(root: Path, folders: Sequence[str], git: Git = run_git) -> dict[str, bool]:
    """List every file under some folders, or named, and whether git could bring it back.

    Args:
        root: Repository root.
        folders: Folders or files about to be removed.
        git: Runs one git command.

    Returns:
        True for each file that is tracked and unchanged, False for one that would be lost.
    """
    found = sorted(
        path.relative_to(root).as_posix()
        for folder in folders
        for path in (root / folder, *(root / folder).rglob("*"))
        if path.is_file()
    )
    tracked = set(git(["ls-files", "-z"], root).split("\0"))
    changed = set(git(["ls-files", "-z", "--modified"], root).split("\0"))
    return {path: path in tracked - changed for path in found}


def apply_plan(plan: Plan, root: Path) -> None:
    """Remove the plan's folders and files, then write its files with LF line endings."""
    for folder in plan.removes:
        if (root / folder).is_file():
            (root / folder).unlink()
        elif (root / folder).exists():
            shutil.rmtree(root / folder)
    for name, text in plan.writes.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
