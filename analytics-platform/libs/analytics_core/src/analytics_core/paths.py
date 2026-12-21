"""Locate files relative to the repository, wherever the caller runs from."""

import tomllib
from pathlib import Path


class RepoRootNotFoundError(FileNotFoundError):
    """Raised when no directory above the starting point is the repository root."""


def find_repo_root(start: Path | None = None) -> Path:
    """Find the repository root at or above a starting point.

    The root is the directory whose ``pyproject.toml`` declares the ``uv`` workspace.
    This also works in a copy of the repository that has no ``.git`` directory.

    Args:
        start: File or directory to search from. Defaults to the working directory.

    Returns:
        The absolute path of the repository root.

    Raises:
        RepoRootNotFoundError: If neither ``start`` nor any parent is the root.
    """
    origin = (start or Path.cwd()).resolve()
    for directory in (origin, *origin.parents):
        if _declares_workspace(directory / "pyproject.toml"):
            return directory
    raise RepoRootNotFoundError(f"No uv workspace root at or above {origin}")


def _declares_workspace(pyproject: Path) -> bool:
    if not pyproject.is_file():
        return False
    config = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    return "workspace" in config.get("tool", {}).get("uv", {})
