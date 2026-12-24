"""Find the one GitHub repository that ``gh`` commands in this checkout should act on.

With several GitHub remotes and no default set, ``gh`` silently picks one, preferring a remote
named ``upstream``, so an issue or comment meant for one repository can land in another. These
functions read the checkout's own git config instead and refuse when it does not settle the
choice.
"""

import re
import subprocess
from functools import cache
from pathlib import Path

from operations import RefusedError

# An https or ssh address of a repository: host, then owner and name.
_ADDRESS = re.compile(r"^(?:[a-z+]+://)?(?:[^@/]+@)?[^/:]+[/:]([^/]+)/([^/]+?)(?:\.git)?/?$")
_SETTING = re.compile(r"^remote\.(.+)\.(url|gh-resolved) (.*)$")


def repo_from_address(address: str) -> str | None:
    """Return ``owner/name`` from a remote's address, or None if it names no repository."""
    match = _ADDRESS.match(address.strip())
    return f"{match[1]}/{match[2]}" if match else None


def choose_repo(settings: str) -> str:
    """Choose the repository from the checkout's remote settings.

    The default that ``gh repo set-default`` records wins. Otherwise there must be exactly one
    repository among the remotes.

    Args:
        settings: Output of ``git config --get-regexp`` for each remote's ``url`` and
            ``gh-resolved``, one ``key value`` pair a line.

    Returns:
        The repository as ``owner/name``.

    Raises:
        RefusedError: If the checkout has no repository remote, or several and no default.
    """
    addresses: dict[str, str] = {}
    resolved: dict[str, str] = {}
    for line in settings.splitlines():
        if match := _SETTING.match(line.strip()):
            remote, key, value = match.groups()
            (addresses if key == "url" else resolved)[remote] = value
    for remote, value in sorted(resolved.items()):
        # gh records "base" for the chosen remote; older versions recorded the repository.
        repo = repo_from_address(addresses.get(remote, "")) if value == "base" else value
        if repo:
            return repo
    repos = sorted({repo for a in addresses.values() if (repo := repo_from_address(a))})
    if len(repos) == 1:
        return repos[0]
    if not repos:
        raise RefusedError(["this checkout has no GitHub remote for gh to act on"])
    raise RefusedError(
        [
            f"this checkout's remotes name {len(repos)} repositories: {', '.join(repos)}",
            "choose the one requests belong to with 'gh repo set-default <owner/name>'",
        ]
    )


@cache
def target_repo(cwd: Path) -> str:
    """Return the repository that ``gh`` commands run in this folder act on.

    Raises:
        RefusedError: If the folder's remotes do not settle it; see ``choose_repo``.
    """
    pattern = r"^remote\..*\.(url|gh-resolved)$"
    result = subprocess.run(
        ["git", "config", "--get-regexp", pattern],
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    # git exits with 1 when nothing matches, which leaves no remotes to choose from.
    return choose_repo(result.stdout)
