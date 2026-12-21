"""Tests for repository-root discovery."""

from pathlib import Path

import pytest
from analytics_core import RepoRootNotFoundError, find_repo_root

WORKSPACE = "[tool.uv.workspace]\nmembers = []\n"


def test_finds_root_from_a_nested_file_past_member_projects(tmp_path: Path) -> None:
    """A member's own pyproject.toml does not count as the root."""
    (tmp_path / "pyproject.toml").write_text(WORKSPACE, encoding="utf-8")
    member = tmp_path / "libs" / "member"
    member.mkdir(parents=True)
    (member / "pyproject.toml").write_text('[project]\nname = "member"\n', encoding="utf-8")
    module = member / "module.py"
    module.touch()

    assert find_repo_root(module) == tmp_path.resolve()


def test_defaults_to_the_working_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With no argument, the search starts where the caller is."""
    (tmp_path / "pyproject.toml").write_text(WORKSPACE, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    assert find_repo_root() == tmp_path.resolve()


def test_raises_when_there_is_no_root(tmp_path: Path) -> None:
    """Outside a repository the failure is explicit."""
    with pytest.raises(RepoRootNotFoundError):
        find_repo_root(tmp_path)
