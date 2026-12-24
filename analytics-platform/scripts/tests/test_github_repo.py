"""Tests for finding the repository ``gh`` commands act on."""

import subprocess
from pathlib import Path

import pytest
from github_repo import choose_repo, repo_from_address, target_repo
from operations import RefusedError

ORIGIN = "remote.origin.url https://github.com/Max-Garza/analytics-factory-test.git"
UPSTREAM = "remote.upstream.url git@github.com:Max-Garza/analytics-factory.git"


@pytest.mark.parametrize(
    ("address", "repo"),
    [
        ("https://github.com/owner/name.git", "owner/name"),
        ("https://github.com/owner/name", "owner/name"),
        ("https://github.com/owner/name/", "owner/name"),
        ("git@github.com:owner/name.git", "owner/name"),
        ("ssh://git@github.com/owner/name.git", "owner/name"),
        ("https://token@github.example.com/owner/name.git", "owner/name"),
        ("../elsewhere", None),
        ("", None),
    ],
)
def test_repo_from_address(address: str, repo: str | None) -> None:
    """Https and ssh forms give owner and name; a local path gives none."""
    assert repo_from_address(address) == repo


def test_one_remote_is_the_repository() -> None:
    """A checkout with only its origin needs no default."""
    assert choose_repo(ORIGIN) == "Max-Garza/analytics-factory-test"


def test_two_remotes_of_one_repository_are_not_a_choice() -> None:
    """Two names for the same repository leave nothing to choose."""
    same = "remote.mirror.url git@github.com:Max-Garza/analytics-factory-test.git"
    assert choose_repo(f"{ORIGIN}\n{same}") == "Max-Garza/analytics-factory-test"


def test_several_repositories_need_a_default() -> None:
    """Without a default, gh would pick upstream: refuse and say how to choose."""
    with pytest.raises(RefusedError) as refused:
        choose_repo(f"{ORIGIN}\n{UPSTREAM}")
    reasons = "\n".join(refused.value.reasons)
    assert (
        "2 repositories: Max-Garza/analytics-factory, Max-Garza/analytics-factory-test" in reasons
    )
    assert "gh repo set-default <owner/name>" in reasons


@pytest.mark.parametrize("remote", ["origin", "upstream"])
def test_default_wins(remote: str) -> None:
    """The remote that gh repo set-default chose is used, whichever it is."""
    settings = f"{ORIGIN}\n{UPSTREAM}\nremote.{remote}.gh-resolved base"
    expected = {
        "origin": "Max-Garza/analytics-factory-test",
        "upstream": "Max-Garza/analytics-factory",
    }
    assert choose_repo(settings) == expected[remote]


def test_older_default_names_the_repository() -> None:
    """Older gh versions recorded the repository itself."""
    settings = f"{ORIGIN}\n{UPSTREAM}\nremote.upstream.gh-resolved someone/fork"
    assert choose_repo(settings) == "someone/fork"


def test_no_remote_refuses() -> None:
    """Without a remote there is nowhere for an issue to go."""
    with pytest.raises(RefusedError, match="no GitHub remote"):
        choose_repo("")


def test_target_repo_reads_the_checkout(tmp_path: Path) -> None:
    """It reads the folder's own git config, and a folder with no remotes refuses."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(RefusedError):
        target_repo(tmp_path)
    url = "https://github.com/owner/name.git"
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", url], check=True)
    target_repo.cache_clear()
    assert target_repo(tmp_path) == "owner/name"
