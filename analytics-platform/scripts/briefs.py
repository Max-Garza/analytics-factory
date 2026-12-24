"""Validate request briefs, turn one into a GitHub issue, and update the brief of an issue.

Usage: ``uv run python analytics-platform/scripts/briefs.py <command>``

``issue`` and ``update`` only show what they would change unless ``--yes`` is given. ``fetch`` and
``update`` read the issue, so they need the ``gh`` CLI, signed in, as creating an issue does.
``validate`` and the preview of ``issue`` work offline.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import plan_comment
import request_issue
from analytics_core import find_repo_root
from brief_format import Brief, validate_brief
from github_repo import target_repo
from operations import RefusedError
from protect_main import Gh, run_gh
from registry import DOMAIN_REGISTRY, TASK_REGISTRY, Registry, parse_registry
from sub_issues import work_issues


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(description="Validate request briefs and publish them.")
    parser.add_argument("--root", type=Path, help="repository root (default: this one)")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="report what is wrong with briefs")
    validate.add_argument("files", nargs="+", type=Path, metavar="FILE")
    issue = commands.add_parser("issue", help="create an issue; shows it only, without --yes")
    issue.add_argument("file", type=Path, metavar="FILE")
    issue.add_argument("--yes", action="store_true", help="create it on GitHub")
    fetch = commands.add_parser("fetch", help="write the brief an issue holds to a new file")
    fetch.add_argument("number", type=int, metavar="ISSUE")
    fetch.add_argument("file", type=Path, metavar="FILE")
    update = commands.add_parser(
        "update", help="replace the brief of an issue; shows the change only, without --yes"
    )
    update.add_argument("number", type=int, metavar="ISSUE")
    update.add_argument("file", type=Path, metavar="FILE")
    update.add_argument("--yes", action="store_true", help="change the issue on GitHub")
    return parser


def read_registry(root: Path) -> Registry:
    """Read the registries.

    Raises:
        RefusedError: If they have problems, so a brief cannot be checked against them.
    """
    paths = [path for path in (DOMAIN_REGISTRY, TASK_REGISTRY) if (root / path).is_file()]
    files = {path: (root / path).read_text(encoding="utf-8") for path in paths}
    registry, problems = parse_registry(files)
    if problems:
        raise RefusedError(problems)
    return registry


def check_file(path: Path, registry: Registry) -> tuple[Brief, str, list[str]]:
    """Read and validate one file.

    Returns:
        The brief, its text and its problems, one of which may be that it cannot be read.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Brief(), "", ["there is no such file"]
    except (OSError, UnicodeDecodeError) as error:
        return Brief(), "", [f"cannot be read as text: {error}"]
    brief, problems = validate_brief(text, registry)
    return brief, text, problems


def validate(paths: Sequence[Path], registry: Registry) -> bool:
    """Print the result for each file and say whether all are valid."""
    valid = True
    for path in paths:
        brief, _, problems = check_file(path, registry)
        print(f"{path}: {f'{len(problems)} problem(s)' if problems else 'valid'}")
        for problem in problems:
            print(f"  {problem}")
        if not problems:
            for gap in request_issue.list_gaps(brief):
                print(f"  not known yet: {gap}")
        valid = valid and not problems
    return valid


def publish(path: Path, registry: Registry, apply: bool, repo: str, gh: Gh = run_gh) -> None:
    """Show the issue for one brief, or create it.

    Args:
        path: The brief.
        registry: Parsed registries.
        apply: Create the issue; otherwise only print it, without calling GitHub.
        repo: The repository, as ``owner/name``, that ``gh`` creates the issue in. The preview
            names it, so the requester can see where the issue will be public.
        gh: Runs one ``gh`` command.

    Raises:
        RefusedError: If the brief is invalid, already has an issue, or ``gh`` is missing.
    """
    brief, text, problems = check_file(path, registry)
    if problems:
        raise RefusedError([f"{path}: {problem}" for problem in problems])
    draft = request_issue.build_draft(brief, text, registry)
    if not apply:
        print(f"Repository: {repo}")
        print(f"Title: {draft.title}\nLabels: {', '.join(draft.labels)}\n\n{draft.body}")
        print(f"Preview only: nothing was created. Run again with --yes to create it in {repo}.")
        print("The issue is public: check that every name, address and figure is fictional.")
        return
    try:
        url = _create(draft, text, gh)
    except FileNotFoundError as error:
        raise RefusedError(
            ["creating an issue needs the gh CLI (https://cli.github.com), signed in"]
        ) from error
    print(f"Created {url}")


def fetch(number: int, path: Path, gh: Gh = run_gh) -> None:
    """Write the brief a request issue holds to a new file, so it can be edited.

    Raises:
        RefusedError: If the issue holds no brief, the file exists, or ``gh`` is missing.
    """
    body = json.loads(_gh(gh, ["issue", "view", str(number), "--json", "body"]))["body"]
    text = request_issue.read_brief(body)
    if not text.strip():
        raise RefusedError([f"issue #{number} holds no brief"])
    try:
        with path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)
    except FileExistsError as error:
        raise RefusedError([f"{path} already exists: choose another file"]) from error
    print(f"Wrote the brief of issue #{number} to {path}")


def update(number: int, path: Path, registry: Registry, apply: bool, gh: Gh = run_gh) -> None:
    """Show how an issue changes when its brief is replaced, or change it.

    The issue is rebuilt as creating it from the new brief would build it, and the clarification
    label follows the new brief. A plan already posted then answers the old brief, so it must be
    planned again before it can be approved. Open sub-issues are named and left as they are: they
    follow the plan they were created from until a new version is approved.

    Args:
        number: The request issue.
        path: The new brief.
        registry: Parsed registries.
        apply: Change the issue; otherwise only print the change.
        gh: Runs one ``gh`` command.

    Raises:
        RefusedError: If the brief is invalid, the issue cannot take it, or ``gh`` is missing.
    """
    brief, text, problems = check_file(path, registry)
    if problems:
        raise RefusedError([f"{path}: {problem}" for problem in problems])
    fields = f"{plan_comment.REQUEST_FIELDS},url"
    data = json.loads(_gh(gh, ["issue", "view", str(number), "--json", fields]))
    request = plan_comment.read_request(data)
    current = request_issue.CurrentIssue(number, request.state, request.labels, request.body)
    query = ["issue", "list", "--label", request_issue.LABEL, "--state", "all", "--limit", "1000"]
    listed = json.loads(_gh(gh, [*query, "--json", "number,url,body"]))
    others = [
        request_issue.ExistingIssue(item["url"], item["body"])
        for item in listed
        if item["number"] != number
    ]
    change = request_issue.plan_update(current, brief, text, registry, others)
    if change.refusals:
        raise RefusedError(list(change.refusals))
    posted, _, _ = plan_comment.current_plan(request.comments)
    stale = (
        f"Plan {posted.stamp.version} on the issue answers the old brief: post a new version "
        "before anyone approves it."
        if posted
        else ""
    )
    left = _left_behind(sorted(each.number for each in work_issues({number}, gh) if each.open))
    stale = "\n".join(line for line in (stale, left) if line)
    labels = [f"add {name}" for name in change.add] + [f"remove {name}" for name in change.remove]
    if not apply:
        print(f"Issue: #{number}\nTitle: {change.title}")
        print(f"Labels: {', '.join(labels) if labels else 'unchanged'}\n\n{change.body}")
        if stale:
            print(stale)
        print("Preview only: nothing was changed. Run again with --yes to update the issue.")
        print("The issue is public: check that every name, address and figure is fictional.")
        return
    for name in change.add:
        description, color = request_issue.LABELS[name]
        _gh(
            gh, ["label", "create", name, "--force", "--description", description, "--color", color]
        )
    words = ["issue", "edit", str(number), "--title", change.title, "--body-file", "-"]
    words += [word for name in change.add for word in ("--add-label", name)]
    words += [word for name in change.remove for word in ("--remove-label", name)]
    _gh(gh, words, change.body)
    print(f"Updated {data['url']}" + (f" ({', '.join(labels)})" if labels else ""))
    if stale:
        print(stale)


def _left_behind(numbers: Sequence[int]) -> str:
    """Say which open sub-issues still describe the old brief, or nothing if there are none."""
    if not numbers:
        return ""
    names = ", ".join(f"#{number}" for number in numbers)
    return (
        f"Open sub-issues {names} still describe the old brief. They change only when a new plan "
        "for this brief is approved; this update leaves them as they are."
    )


def _gh(gh: Gh, words: Sequence[str], body: str | None = None) -> str:
    try:
        return gh(words, body)
    except FileNotFoundError as error:
        raise RefusedError(["this needs the gh CLI (https://cli.github.com), signed in"]) from error


def _create(draft: request_issue.Draft, text: str, gh: Gh) -> str:
    query = ["issue", "list", "--label", request_issue.LABEL, "--state", "all"]
    listed = json.loads(gh([*query, "--limit", "1000", "--json", "url,body"], None))
    issues = [request_issue.ExistingIssue(item["url"], item["body"]) for item in listed]
    if duplicate := request_issue.find_duplicate(text, issues):
        raise RefusedError([f"this brief already has an issue: {duplicate.url}"])
    for label in draft.labels:
        description, color = request_issue.LABELS[label]
        details = ["--description", description, "--color", color]
        gh(["label", "create", label, "--force", *details], None)
    create = ["issue", "create", "--title", draft.title, "--body-file", "-"]
    for label in draft.labels:
        create += ["--label", label]
    return gh(create, draft.body).strip()


def main(
    argv: Sequence[str] | None = None,
    gh: Gh = run_gh,
    repo: Callable[[Path], str] = target_repo,
) -> int:
    """Parse the command line and run it.

    Args:
        argv: The arguments; the process's own by default.
        gh: Runs one ``gh`` command.
        repo: Finds the repository ``gh`` acts on from a folder; see ``github_repo``.
    """
    args = build_parser().parse_args(argv)
    try:
        registry = read_registry(args.root or find_repo_root(Path(__file__)))
        if args.command == "validate":
            return 0 if validate(args.files, registry) else 1
        if args.command == "fetch":
            fetch(args.number, args.file, gh)
        elif args.command == "update":
            update(args.number, args.file, registry, args.yes, gh)
        else:
            publish(args.file, registry, args.yes, repo(Path.cwd()), gh)
        return 0
    except RefusedError as refused:
        outcome = {"issue": "no issue was created", "fetch": "nothing was written"}
        heading = f"Refused; {outcome.get(args.command, 'nothing was changed')}:"
        print(heading, *refused.reasons, sep="\n  ", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(f"{error.cmd[0]} failed: {(error.stderr or '').strip()}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    # Briefs may hold characters that a Windows pipe cannot encode by default.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
