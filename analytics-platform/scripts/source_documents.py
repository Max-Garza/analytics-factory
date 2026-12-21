"""Report, show and record changes to the documents that domains and tasks depend on.

Usage: ``uv run python analytics-platform/scripts/source_documents.py <command>``

``OWNER`` is ``domains/<slug>`` or ``tasks/<slug>``. ``notify`` only shows what it would do to
the GitHub issue unless ``--yes`` is given; it needs the ``gh`` CLI.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import documents
import notification
import repository
from analytics_core import find_repo_root
from operations import RefusedError, read_records
from protect_main import Gh, run_gh
from registry import Registry, parse_registry


@dataclass(frozen=True)
class State:
    """The documents each owner lists now, and what each has reviewed."""

    registry: Registry
    current: dict[str, dict[str, str]]
    reviewed: dict[str, dict[str, str]]

    def changes(self, owner: str) -> list[documents.Change]:
        """Return what awaits review for one owner."""
        return documents.compare(self.current[owner], self.reviewed.get(owner, {}))


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(description="Track changes to source documents.")
    parser.add_argument("--root", type=Path, help="repository root (default: this one)")
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status", help="list what awaits review")
    status.add_argument("owner", nargs="?", metavar="OWNER")
    status.add_argument("--json", action="store_true", help="print JSON")
    diff = commands.add_parser("diff", help="show how documents differ from those reviewed")
    diff.add_argument("owner", metavar="OWNER")
    record = commands.add_parser("record", help="record documents as reviewed")
    record.add_argument("owner", metavar="OWNER")
    record.add_argument("paths", nargs="*", metavar="PATH", help="default: all of the owner's")
    notify = commands.add_parser("notify", help="keep the GitHub issue up to date")
    notify.add_argument("--yes", action="store_true", help="write to GitHub")
    return parser


def read_state(root: Path, git: repository.Git = repository.run_git) -> State:
    """Read the registries, the listed documents and the review records.

    Raises:
        RefusedError: If a registry or record cannot be read, so changes could be missed.
    """
    files = repository.read_snapshot(root, git)
    registry, problems = parse_registry(files)
    reviewed, record_problems = read_records(files, registry)
    if problems or record_problems:
        raise RefusedError(problems + record_problems)
    listed = documents.listings(registry)
    records = {documents.record_path(owner) for owner in listed}
    current = {}
    for owner, paths in listed.items():
        # Bytes, because the snapshot leaves files that are not UTF-8 text empty.
        current[owner] = {
            path: documents.fingerprint((root / path).read_bytes())
            for path in documents.listed_files(files, paths)
            if path not in records
        }
    return State(registry, current, reviewed)


def require_owner(state: State, owner: str) -> None:
    """Refuse a name that is not a registered domain or task.

    Raises:
        RefusedError: If it is not.
    """
    if owner not in state.current:
        raise RefusedError([f"'{owner}' is not domains/<slug> or tasks/<slug> in a registry"])


def show_status(state: State, owner: str | None, as_json: bool) -> None:
    """Print what awaits review, for one owner or all of them."""
    owners = [owner] if owner else list(state.current)
    found = {name: changes for name in owners if (changes := state.changes(name))}
    if as_json:
        report = [
            {"owner": name, "changes": [asdict(change) for change in changes]}
            for name, changes in found.items()
        ]
        print(json.dumps(report, indent=2))
        return
    for name, changes in found.items():
        print(name)
        for change in changes:
            print(f"  {change.kind:8} {change.path}")
    if not found:
        print("Nothing awaits review.")


def describe_change(
    root: Path, change: documents.Change, reviewed: str, git: repository.Git
) -> str:
    """Show one document's differences, or say why they cannot be shown."""
    path = change.path
    if change.kind == "new":
        return f"{path}: new; read it in full."
    if change.kind == "removed":
        return f"{path}: removed, or no longer listed."
    content = documents.normalize((root / path).read_bytes())
    if b"\0" in content:
        return f"{path}: changed; it is not text, so read it in full."
    try:
        before = git(["cat-file", "blob", reviewed], root)
        after = content.decode("utf-8")
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        return f"{path}: changed; the reviewed version cannot be shown, so read it in full."
    return documents.unified_diff(path, before, after)


def show_diff(root: Path, state: State, owner: str, git: repository.Git) -> None:
    """Print how each of an owner's documents differs from the version reviewed."""
    changes = state.changes(owner)
    for change in changes:
        reviewed = state.reviewed.get(owner, {}).get(change.path, "")
        print(describe_change(root, change, reviewed, git))
    if not changes:
        print("Nothing awaits review.")


def record(root: Path, state: State, owner: str, paths: Sequence[str]) -> None:
    """Record an owner's documents, or the named ones, as they are now.

    Raises:
        RefusedError: If a named path is neither listed nor recorded for the owner.
    """
    current = state.current[owner]
    reviewed = dict(state.reviewed.get(owner, {}))
    unknown = [path for path in paths if path not in current and path not in reviewed]
    if unknown:
        raise RefusedError([f"'{path}' is not a document of {owner}" for path in unknown])
    for path in set(paths) or {*current, *reviewed}:
        if path in current:
            reviewed[path] = current[path]
        else:
            del reviewed[path]

    name = documents.record_path(owner)
    target = root / name
    if reviewed:
        text = documents.render_record(reviewed)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        print(f"Recorded {name}")
    elif target.exists():
        target.unlink()
        print(f"Removed {name}: nothing left to record")
    else:
        print(f"{owner} lists no documents.")


def findings_of(state: State) -> list[notification.Finding]:
    """Gather each affected owner's changes with who looks after it."""
    found = []
    for owner in state.current:
        if not (changes := state.changes(owner)):
            continue
        kind, slug = owner.split("/")
        # Tasks have no owners of their own.
        code_owners = (
            state.registry.domains[slug].code_owners
            if kind == "domains"
            else state.registry.platform_owners
        )
        found.append(notification.Finding(owner, code_owners, tuple(changes)))
    return found


def notify(state: State, apply: bool, gh: Gh = run_gh) -> None:
    """Bring the GitHub issue in line with what awaits review.

    Args:
        state: Documents and records.
        apply: Write to GitHub; otherwise only print what would happen.
        gh: Runs one ``gh`` command.
    """
    repo = json.loads(gh(["repo", "view", "--json", "url,defaultBranchRef"], None))
    query = ["issue", "list", "--label", notification.LABEL, "--state", "open"]
    listed = json.loads(gh([*query, "--limit", "100", "--json", "number,body"], None))
    issues = [notification.Issue(item["number"], item["body"]) for item in listed]

    findings = findings_of(state)
    title = body = None
    if findings:
        title = notification.build_title(findings)
        files_url = f"{repo['url']}/blob/{repo['defaultBranchRef']['name']}"
        body = notification.build_body(findings, files_url)
    action = notification.decide(body, issues)

    number = f" #{action.number}" if action.number else ""
    if apply:
        _write_issue(action, title, body, gh)
        print(f"Issue action: {action.kind}{number}.")
        return
    wording = "leave issues as they are" if action.kind == "none" else f"{action.kind} the issue"
    print(f"Preview: would {wording}{number}.")
    if body:
        print(f"\n**{title}**\n\n{body}")


def _write_issue(action: notification.Action, title: str | None, body: str | None, gh: Gh) -> None:
    number = str(action.number)
    if action.kind == "create":
        description = "Source documents awaiting review"
        gh(["label", "create", notification.LABEL, "--force", "--description", description], None)
        create = ["issue", "create", "--title", title, "--label", notification.LABEL]
        gh([*create, "--body-file", "-"], body)
    elif action.kind == "update":
        # The comment first: should the edit then fail, the next run tries both again.
        gh(["issue", "comment", number, "--body", notification.UPDATE_COMMENT], None)
        gh(["issue", "edit", number, "--title", title, "--body-file", "-"], body)
    elif action.kind == "close":
        gh(["issue", "close", number, "--comment", notification.CLOSING_COMMENT], None)


def run(args: argparse.Namespace, root: Path, gh: Gh = run_gh) -> None:
    """Run one parsed command.

    Raises:
        RefusedError: If the command must not go ahead.
    """
    git = repository.run_git
    state = read_state(root, git)
    if args.command == "notify":
        notify(state, args.yes, gh)
        return
    if args.owner:
        require_owner(state, args.owner)
    if args.command == "status":
        show_status(state, args.owner, args.json)
    elif args.command == "diff":
        show_diff(root, state, args.owner, git)
    else:
        record(root, state, args.owner, args.paths)


def main(argv: Sequence[str] | None = None, gh: Gh = run_gh) -> int:
    """Parse the command line and run it."""
    args = build_parser().parse_args(argv)
    try:
        run(args, args.root or find_repo_root(Path(__file__)), gh)
        return 0
    except RefusedError as refused:
        print("Refused; nothing was changed:", *refused.reasons, sep="\n  ", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(f"{error.cmd[0]} failed: {error.stderr.strip()}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    # Documents may hold characters that a Windows pipe cannot encode by default.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
