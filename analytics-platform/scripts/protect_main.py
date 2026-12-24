"""Protect ``main`` on the hosted GitHub repository with a ruleset.

Usage: ``uv run python analytics-platform/scripts/protect_main.py [--approvals N]``

Requires the ``gh`` CLI, signed in as a repository administrator. Safe to run again: the
existing ruleset is updated in place.
"""

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from github_repo import target_repo
from operations import RefusedError

RULESET_NAME = "protect-main"
# Must match the job name in .github/workflows/check.yml.
REQUIRED_CHECK = "check"
# Must match the job name in .github/workflows/work-check.yml.
WORK_CHECK = "work"
REQUIRED_CHECKS = (REQUIRED_CHECK, WORK_CHECK)

Gh = Callable[[Sequence[str], str | None], str]


def build_ruleset(approvals: int) -> dict:
    """Build the ruleset that protects ``main``.

    Changes must arrive by pull request with the required checks passing: the repository's own
    check, and the work check that keeps request work in order. Direct pushes, forced pushes and
    deletion are rejected, with no bypass for administrators.

    Args:
        approvals: Approving reviews a pull request needs. Use 0 for a single maintainer,
            who cannot approve their own pull request.

    Returns:
        The request body for GitHub's repository ruleset API.
    """
    return {
        "name": RULESET_NAME,
        "target": "branch",
        "enforcement": "active",
        "bypass_actors": [],
        "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": approvals,
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": False,
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": False,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": True,
                    "required_status_checks": [{"context": name} for name in REQUIRED_CHECKS],
                },
            },
        ],
    }


def find_ruleset_id(rulesets: Sequence[dict], name: str) -> int | None:
    """Return the id of the ruleset with this name, or None if there is none."""
    return next((ruleset["id"] for ruleset in rulesets if ruleset["name"] == name), None)


def run_gh(args: Sequence[str], body: str | None = None) -> str:
    """Run a ``gh`` command, sending ``body`` to its standard input, and return its output.

    The command acts on the repository ``target_repo`` finds for the current folder, unless
    ``GH_REPO`` already names one, so it never lands in a repository ``gh`` guessed.

    Raises:
        RefusedError: If the folder's remotes do not settle the repository.
    """
    env = dict(os.environ)
    env.setdefault("GH_REPO", target_repo(Path.cwd()))
    result = subprocess.run(
        ["gh", *args], input=body, capture_output=True, encoding="utf-8", check=True, env=env
    )
    return result.stdout


def protect_main(repo: str, approvals: int, gh: Gh = run_gh) -> str:
    """Create the ruleset on a repository, or update it if it already exists.

    Args:
        repo: Repository as ``owner/name``.
        approvals: Approving reviews a pull request needs.
        gh: Runs one ``gh`` command.

    Returns:
        ``"created"`` or ``"updated"``.
    """
    endpoint = f"repos/{repo}/rulesets"
    existing = json.loads(gh(["api", f"{endpoint}?includes_parents=false&per_page=100"], None))
    ruleset_id = find_ruleset_id(existing, RULESET_NAME)
    method, path = ("POST", endpoint) if ruleset_id is None else ("PUT", f"{endpoint}/{ruleset_id}")
    gh(["api", "--method", method, path, "--input", "-"], json.dumps(build_ruleset(approvals)))
    return "created" if ruleset_id is None else "updated"


def _non_negative(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return number


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and protect ``main``."""
    parser = argparse.ArgumentParser(description="Protect main on the hosted repository.")
    parser.add_argument("--repo", help="owner/name (default: the current repository)")
    parser.add_argument("--approvals", type=_non_negative, default=1, help="default: 1")
    args = parser.parse_args(argv)
    try:
        repo = args.repo or target_repo(Path.cwd())
        outcome = protect_main(repo, args.approvals)
    except RefusedError as refused:
        print("Refused:", *refused.reasons, sep="\n  ", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        print(f"gh failed: {error.stderr.strip()}", file=sys.stderr)
        return 1
    print(f"Ruleset '{RULESET_NAME}' {outcome} on {repo} ({args.approvals} approval(s) required).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
