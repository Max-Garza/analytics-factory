"""Manage the repository's domains and tasks.

Usage: ``uv run python analytics-platform/scripts/manage.py <command>``

Run with ``--help`` for the commands. Deleting and clearing the demo only list what would
happen unless ``--yes`` is given.
"""

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import operations
import repository
from analytics_core import find_repo_root
from registry import TRACKS, BusinessOwner, is_slug, parse_registry


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(description="Manage domains and tasks.")
    parser.add_argument("--root", type=Path, help="repository root (default: this one)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="report inconsistencies")
    commands.add_parser("sync", help="create missing domain folders and regenerate files")
    commands.add_parser("codeowners", help="regenerate the code owners file")

    domain = commands.add_parser("domain", help="onboard or delete a domain")
    domain_actions = domain.add_subparsers(dest="action", required=True)
    onboard = domain_actions.add_parser("onboard", help="add a domain")
    onboard.add_argument("slug")
    onboard.add_argument("--name", required=True)
    onboard.add_argument("--description", required=True)
    onboard.add_argument(
        "--business-owner",
        action="append",
        required=True,
        nargs=3,
        metavar=("ROLE", "NAME", "EMAIL"),
        help="who to contact; repeatable",
    )
    onboard.add_argument(
        "--code-owner", action="append", required=True, help="GitHub handle; repeatable"
    )

    task = commands.add_parser("task", help="onboard or delete a task")
    task_actions = task.add_subparsers(dest="action", required=True)
    onboard = task_actions.add_parser("onboard", help="add a task")
    onboard.add_argument("slug")
    onboard.add_argument("--description", required=True, help="what belongs in the task")
    onboard.add_argument(
        "--track",
        required=True,
        choices=TRACKS,
        help="persistent if its work keeps running after delivery, ad_hoc if delivered once",
    )
    onboard.add_argument(
        "--domain-folders",
        nargs="*",
        default=["."],
        help="where domain folders go inside the task (default: '.'; give none for no domains)",
    )

    demo = commands.add_parser("demo", help="clear the example content")
    demo_actions = demo.add_subparsers(dest="action", required=True)
    clear = demo_actions.add_parser(
        "clear", help="remove the demo and reset master; lists only, without --yes"
    )
    clear.add_argument(
        "--tasks", action="store_true", help="also remove every task and what only serves them"
    )
    clear.add_argument("--yes", action="store_true", help="apply it")

    for actions in (domain_actions, task_actions):
        delete = actions.add_parser("delete", help="remove it; lists only, without --yes")
        delete.add_argument("slug")
        delete.add_argument("--yes", action="store_true", help="apply the deletion")
    return parser


def plan_for(args: argparse.Namespace, root: Path, files: dict[str, str]) -> operations.Plan:
    """Turn a changing command into a plan.

    Raises:
        operations.RefusedError: If the command must not go ahead.
    """
    if args.command == "sync":
        return operations.plan_sync(files)
    if args.command == "codeowners":
        return operations.plan_codeowners(files)
    if args.command == "demo":
        if args.tasks:
            return operations.plan_clear_demo_and_tasks(files)
        return operations.plan_clear_demo(files)
    if args.action == "delete":
        delete = (
            operations.plan_delete_domain
            if args.command == "domain"
            else operations.plan_delete_task
        )
        return delete(files, args.slug)
    if args.command == "task":
        exists = any((root / path).exists() for path in (args.slug, f"tasks/{args.slug}"))
        return operations.plan_onboard_task(
            files,
            args.slug,
            description=args.description,
            track=args.track,
            domain_folders=args.domain_folders,
            exists=exists,
        )
    registry, _ = parse_registry(files)
    occupied = [
        path
        for path in registry.domain_paths(args.slug)
        if is_slug(args.slug) and repository.has_files(root, path)
    ]
    return operations.plan_onboard_domain(
        files,
        args.slug,
        name=args.name,
        description=args.description,
        business_owners=[BusinessOwner(*values) for values in args.business_owner],
        code_owners=args.code_owner,
        occupied=occupied,
    )


def run(args: argparse.Namespace, root: Path) -> int:
    """Run one parsed command and return its exit code."""
    files = repository.read_snapshot(root)
    if args.command == "validate":
        problems = operations.validate(files)
        for problem in problems:
            print(problem)
        print(f"{len(problems)} problem(s)." if problems else "Domains and tasks are consistent.")
        return 1 if problems else 0

    plan = plan_for(args, root, files)
    preview = getattr(args, "action", None) in ("delete", "clear") and not args.yes
    if plan.removes:
        print("Would remove:" if preview else "Removing:")
        for line in operations.removal_lines(repository.files_to_remove(root, plan.removes)):
            print(f"  {line}")
    for path in plan.writes:
        print(f"{'Would write' if preview else 'Writing'} {path}")
    if preview:
        print("Nothing changed. Run again with --yes to apply.")
    elif plan.writes or plan.removes:
        repository.apply_plan(plan, root)
        if getattr(args, "tasks", False):
            print("Now run 'uv lock' and 'uv sync'.")
    else:
        print("Nothing to change.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and run it."""
    args = build_parser().parse_args(argv)
    try:
        root = args.root or find_repo_root(Path(__file__))
        return run(args, root)
    except operations.RefusedError as refused:
        print("Refused; nothing was changed:", *refused.reasons, sep="\n  ", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(f"git failed: {error.stderr.strip()}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
