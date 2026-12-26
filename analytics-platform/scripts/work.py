"""Check, carry out and report the stages of request work, from evidence on GitHub.

Usage: ``uv run python analytics-platform/scripts/work.py <command>``

``check <pr>`` is the required work check: it fails when a pull request may not serve its sub-issue
yet. ``status <issue>`` prints a sub-issue's stages and changes nothing; with ``--yes`` it writes
the sub-issue's status comment. The after-merge workflow runs the rest for the commit a merge made:
``find <sha>`` prints the sub-issue as lines for ``$GITHUB_OUTPUT``, ``run <stage> <sha>`` carries
out one stage, and ``close <sha>`` reports the result and closes the sub-issue once every stage
passed. ``check`` and ``close`` also rewrite the status comment, which is display only. All of them
need the ``gh`` CLI, signed in. ``lifecycle`` makes every decision; this module only gathers facts
and acts on them.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import lifecycle
from analytics_core import find_repo_root
from briefs import read_registry
from lifecycle import AFTER_MERGE, PUBLISH, Check, IssueComment, Progress, Pull, Run, Work
from operations import RefusedError
from plan_approval import read_marker
from protect_main import WORK_CHECK, Gh, run_gh
from registry import Registry
from request_issue import WORK_LABEL
from sub_issues import PULL_FIELDS, list_pulls, pulls_for

_ISSUE_FIELDS = "number,title,state,stateReason,labels,body,blockedBy,blocking,comments"
_SHA = re.compile(r"[0-9a-f]{7,40}")
_COMMENT_ID = re.compile(r"#issuecomment-(\d+)$")
_COMMENTS = "repos/{owner}/{repo}/issues/comments"
# The check each task runs at verify and monitor, by task and stage, as arguments for Python. No
# task defines one yet, so those stages pass and say so; a task's own change adds its check here.
TASK_CHECKS: dict[tuple[str, str], tuple[str, ...]] = {}
# What publish runs, as arguments for Python, with ``{data}`` for a folder that is thrown away.
# The demo has no production environment: it builds and publishes on the runner instead.
PUBLISH_STEPS: tuple[tuple[str, ...], ...] = ()
# tasks:begin
PUBLISH_STEPS = (
    ("-m", "data_generation", "generate", "--scale", "0.1", "--data-dir", "{data}"),
    ("analytics-platform/scripts/pipeline.py", "--data-dir", "{data}", "run"),
)
# tasks:end

# Runs one command in a folder and returns its exit code and output.
Runner = Callable[[Sequence[str], Path], tuple[int, str]]
Say = Callable[[str], None]


def run_command(command: Sequence[str], cwd: Path) -> tuple[int, str]:
    """Run a command, print its output, and return its exit code and output."""
    result = subprocess.run(
        command, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace", check=False
    )
    output = (result.stdout or "") + (result.stderr or "")
    print(output, end="", flush=True)
    return result.returncode, output


def _sha(value: str) -> str:
    if not _SHA.fullmatch(value):
        raise argparse.ArgumentTypeError("must be a commit's hexadecimal id")
    return value


class Facts:
    """Gathers the evidence for sub-issues with ``gh``, reading each thing once.

    Args:
        gh: Runs one ``gh`` command.
        registry: Parsed registries of the default branch, which give each task's track.
    """

    def __init__(self, gh: Gh, registry: Registry) -> None:
        """Start with nothing read."""
        self.gh = gh
        self.registry = registry
        self._pulls: list[dict] | None = None
        self._issues: dict[int, dict] = {}

    def pulls(self) -> list[dict]:
        """Every pull request, open, closed or merged."""
        if self._pulls is None:
            self._pulls = list_pulls(self.gh)
        return self._pulls

    def issue(self, number: int) -> dict:
        """One issue with its labels, links and comments."""
        if number not in self._issues:
            words = ["issue", "view", str(number), "--json", _ISSUE_FIELDS]
            self._issues[number] = json.loads(self.gh(words, None))
        return self._issues[number]

    def work(self, number: int) -> Work | None:
        """The facts of a sub-issue, or None if the issue is not request work.

        Raises:
            RefusedError: If its task is not in the task registry, so it has no track.
        """
        data = self.issue(number)
        labels = {label["name"] for label in data.get("labels") or ()}
        marker = read_marker(data.get("body") or "")
        if WORK_LABEL not in labels or not marker:
            return None
        body = data.get("body") or ""
        task = lifecycle.read_task(body)
        if task not in self.registry.tasks:
            raise RefusedError([f"#{number} names task '{task}', which the task registry lacks"])
        pulls = tuple(read_pull(each) for each in pulls_for(number, self.pulls()))
        work = Work(
            number,
            self.registry.tasks[task].track,
            marker[0],
            task,
            data.get("title") or "",
            lifecycle.read_questions(body),
            pulls,
        )
        merged = [pull for pull in pulls if pull.state == "MERGED" and pull.merge_commit]
        if not merged:
            return work
        latest = max(merged, key=lambda pull: (pull.merged, pull.number))
        return replace(work, runs=self.runs(latest.merge_commit))

    def runs(self, sha: str) -> tuple[Run, ...]:
        """The after-merge run that counts for a merge commit, with its steps, if there is one."""
        path = f"actions/workflows/{Path(lifecycle.WORKFLOW_FILE).name}/runs"
        query = f"event=push&branch={lifecycle.DEFAULT_BRANCH}&head_sha={sha}"
        data = json.loads(self.gh(["api", f"repos/{{owner}}/{{repo}}/{path}?{query}"], None))
        found = [read_run(each) for each in data.get("workflow_runs") or ()]
        counted = lifecycle.accepted_run(found, sha)
        return (self.with_steps(counted),) if counted else ()

    def run(self, number: int) -> Run:
        """One workflow run by its id, with its steps."""
        data = json.loads(self.gh(["api", f"repos/{{owner}}/{{repo}}/actions/runs/{number}"], None))
        return self.with_steps(read_run(data))

    def with_steps(self, run: Run) -> Run:
        """A run with each step's conclusion, by name, from all its jobs."""
        path = f"repos/{{owner}}/{{repo}}/actions/runs/{run.id}/jobs"
        jobs = json.loads(self.gh(["api", path], None)).get("jobs") or ()
        steps = {
            step["name"]: step.get("conclusion") or ""
            for job in jobs
            for step in job.get("steps") or ()
        }
        return replace(run, steps=steps)

    def blockers(self, number: int, say: Say = print) -> list[Progress]:
        """Where each sub-issue that blocks this one stands."""
        nodes = (self.issue(number).get("blockedBy") or {}).get("nodes") or ()
        found = []
        for node in nodes:
            work = self.work(node["number"])
            if work is None:
                say(f"Note: #{node['number']} is not request work, so this does not wait for it.")
                continue
            found.append(lifecycle.progress(work))
        return found

    def checks(self, number: int) -> tuple[Check, ...]:
        """The checks on a pull request's head commit."""
        words = ["pr", "view", str(number), "--json", "statusCheckRollup"]
        return read_checks(json.loads(self.gh(words, None)).get("statusCheckRollup") or ())

    def comments(self, number: int) -> tuple[IssueComment, ...]:
        """An issue's comments, read again, since a run may have changed them."""
        words = ["issue", "view", str(number), "--json", "comments"]
        return read_comments(json.loads(self.gh(words, None)).get("comments") or ())


def read_pull(data: dict, checks: tuple[Check, ...] = ()) -> Pull:
    """Read a pull request as ``gh pr`` gives it."""
    return Pull(
        data["number"],
        data.get("body") or "",
        data.get("state") or "OPEN",
        bool(data.get("isDraft")),
        (data.get("mergeCommit") or {}).get("oid") or "",
        data.get("mergedAt") or "",
        checks,
    )


def read_run(data: dict) -> Run:
    """Read a workflow run as the Actions API gives it, without its steps."""
    return Run(
        data["id"],
        data.get("path") or "",
        data.get("event") or "",
        data.get("head_branch") or "",
        data.get("head_sha") or "",
        data.get("status") == "completed",
        {},
        data.get("html_url") or "",
        data.get("updated_at") or "",
    )


def read_checks(rollup: Sequence[dict]) -> tuple[Check, ...]:
    """Read a pull request's checks; a status that is pending has no conclusion yet."""
    found = []
    for each in rollup:
        name = each.get("name") or each.get("context") or ""
        conclusion = each.get("conclusion") or each.get("state") or ""
        conclusion = "" if conclusion.upper() in ("PENDING", "EXPECTED") else conclusion
        found.append(Check(name, conclusion, each.get("completedAt") or ""))
    return tuple(found)


def read_comments(data: Sequence[dict]) -> tuple[IssueComment, ...]:
    """Read an issue's comments as ``gh issue view`` gives them; one without an id is left out."""
    found = []
    for each in data:
        number = _COMMENT_ID.search(each.get("url") or "")
        if number:
            author = (each.get("author") or {}).get("login") or ""
            found.append(
                IssueComment(
                    int(number[1]),
                    each.get("body") or "",
                    author,
                    each.get("authorAssociation") or "",
                )
            )
    return tuple(found)


def _with_own(checks: tuple[Check, ...], own: Check | None) -> tuple[Check, ...]:
    """Put a check's known result in place of the one GitHub still shows as running."""
    if own is None:
        return checks
    return (*(each for each in checks if each.name != own.name), own)


def where_it_stands(
    number: int, facts: Facts, own: tuple[int, Check] | None = None
) -> tuple[Progress, list[str]]:
    """Work out a sub-issue's progress from evidence, with the notes its status adds.

    Args:
        number: The sub-issue.
        facts: Gathers the evidence.
        own: A pull request and the result of a check on it that is known before GitHub shows it,
            as the work check knows its own.

    Raises:
        RefusedError: If the issue is not request work.
    """
    work = facts.work(number)
    if work is None:
        raise RefusedError([f"#{number} is not a sub-issue of a request"])
    blockers = facts.blockers(number)
    pulls = tuple(
        replace(
            pull,
            checks=_with_own(
                facts.checks(pull.number), own[1] if own and own[0] == pull.number else None
            ),
        )
        if pull.state == "OPEN"
        else pull
        for pull in work.pulls
    )
    found = lifecycle.progress(replace(work, pulls=pulls), blockers)
    shown = [pull for pull in pulls if pull.number == found.pull and pull.state == "OPEN"]
    return found, lifecycle.status_notes(found, blockers, shown[0] if shown else None)


def write_status(number: int, text: str, facts: Facts, say: Say = print) -> bool:
    """Leave a sub-issue with exactly one status comment that says ``text``.

    The comment kept is rewritten before any extra one is deleted, so a run cancelled in between
    still leaves a right comment, and the next run deletes what is left.

    Returns:
        Whether anything changed on GitHub.
    """
    edits = lifecycle.status_edits(number, facts.comments(number), text)
    if edits.nothing:
        say(f"The status comment on #{number} is already right.")
        return False
    if edits.create:
        facts.gh(["issue", "comment", str(number), "--body-file", "-"], text)
    if edits.edit is not None:
        path = f"{_COMMENTS}/{edits.edit}"
        facts.gh(["api", "--method", "PATCH", path, "--input", "-"], json.dumps({"body": text}))
    for each in edits.delete:
        facts.gh(["api", "--method", "DELETE", f"{_COMMENTS}/{each}"], None)
    removed = f", removing {len(edits.delete)} extra" if edits.delete else ""
    say(f"{'Wrote' if edits.create else 'Rewrote'} the status comment on #{number}{removed}")
    return True


def show_status(
    number: int, facts: Facts, say: Say = print, own: tuple[int, Check] | None = None
) -> bool:
    """Write a sub-issue's status comment, saying so instead of failing when it cannot.

    The comment is display only, so a failure to write it must not change what a run decided.

    Returns:
        Whether anything changed on GitHub.
    """
    try:
        found, notes = where_it_stands(number, facts, own)
        return write_status(number, lifecycle.status_comment(found, notes), facts, say)
    except (RefusedError, subprocess.CalledProcessError) as error:
        why = "; ".join(error.reasons) if isinstance(error, RefusedError) else error.stderr
        say(f"Note: the status comment on #{number} was not written: {(why or '').strip()}")
        return False


def check(number: int, facts: Facts) -> bool:
    """Print the work check's decision for a pull request, and say whether it passed."""
    words = ["pr", "view", str(number), "--json", PULL_FIELDS]
    pull = read_pull(json.loads(facts.gh(words, None)))
    lines = lifecycle.read_work_for(pull.body)
    if pull.state != "OPEN":
        return closed(number, pull, lines, facts)
    named, named_open, others, blockers = None, False, [], []
    if len(set(lines)) == 1:
        named = facts.work(lines[0])
        if named is not None:
            named_open = facts.issue(lines[0]).get("state") == "OPEN"
            others = [
                each["number"]
                for each in pulls_for(lines[0], facts.pulls())
                if each["state"] == "OPEN" and each["number"] != number
            ]
            blockers = facts.blockers(lines[0])
    decision = lifecycle.decide(pull, named, named_open, others, blockers)
    print(f"Work check for #{number}: {'refused' if decision.refusals else 'passed'}")
    for line in decision.passed:
        print(f"  ok: {line}")
    for line in decision.refusals:
        print(f"  refused: {line}")
    if named is not None and named_open:
        own = Check(WORK_CHECK, "FAILURE" if decision.refusals else lifecycle.SUCCESS)
        show_status(lines[0], facts, own=(number, own))
    return not decision.refusals


def closed(number: int, pull: Pull, lines: Sequence[int], facts: Facts) -> bool:
    """Decide nothing for a pull request no longer open, but refresh the status it leaves behind.

    A pull request closed without a merge no longer serves its sub-issue, so the sub-issue's status
    must stop showing it. A merged one is left to the after-merge run, which writes the status once
    the remaining stages have run.

    Returns:
        Always True: a closed pull request has nothing left to pass.
    """
    if pull.state == "MERGED":
        print(f"#{number} is merged: the after-merge run reports its stages.")
        return True
    print(f"#{number} was closed without a merge: nothing to check.")
    named = lines[0] if len(set(lines)) == 1 else None
    if named and facts.work(named) is not None and facts.issue(named).get("state") == "OPEN":
        show_status(named, facts)
    return True


def status(number: int, facts: Facts, yes: bool = False) -> Progress:
    """Print where a sub-issue stands, and the status comment it should have.

    Without ``yes`` nothing changes; with it the comment is written, for sub-issues that have none.

    Raises:
        RefusedError: If the issue is not request work.
    """
    found, notes = where_it_stands(number, facts)
    for line in [*lifecycle.describe(found), *notes]:
        print(line)
    text = lifecycle.status_comment(found, notes)
    if yes:
        write_status(number, text, facts)
    else:
        print(
            f"\nThe status comment for #{number}, not written: run again with --yes to write it.\n"
        )
        print(text, end="")
    return found


def merged_work(sha: str, facts: Facts) -> tuple[int, Work] | str:
    """Find the pull request a merge commit came from and the sub-issue it serves.

    Returns:
        The pull request's number and the sub-issue's facts, or why it is not request work.
    """
    path = f"repos/{{owner}}/{{repo}}/commits/{sha}/pulls"
    found = [
        p for p in json.loads(facts.gh(["api", path], None)) if p.get("merge_commit_sha") == sha
    ]
    if not found:
        return f"no pull request was merged as {sha}"
    pull = found[0]
    lines = lifecycle.read_work_for(pull.get("body") or "")
    if len(set(lines)) != 1:
        return f"#{pull['number']} serves {'no sub-issue' if not lines else 'more than one'}"
    work = facts.work(lines[0])
    if work is None:
        return f"#{lines[0]}, which #{pull['number']} names, is not a sub-issue of a request"
    return pull["number"], work


def find(sha: str, facts: Facts) -> None:
    """Print the sub-issue a merge serves as ``name=value`` lines, or nothing if there is none."""
    found = merged_work(sha, facts)
    if isinstance(found, str):
        print(f"Not request work: {found}.", file=sys.stderr)
        return
    _, work = found
    print(f"issue={work.number}\nrequest={work.request}\ntrack={work.track}")


def carry_out(
    stage: str, sha: str, root: Path, facts: Facts, runner: Runner, log: Path | None
) -> bool:
    """Carry out one after-merge stage for the work a merge commit holds, and say if it passed.

    Publish runs ``PUBLISH_STEPS``. Verify and monitor run the task's check, and pass, saying so,
    when the task defines none. The output is written to ``log`` for the result comment.

    Raises:
        RefusedError: If the commit is not request work, or the stage is not one of its track.
    """
    found = merged_work(sha, facts)
    if isinstance(found, str):
        raise RefusedError([found])
    _, work = found
    if stage not in lifecycle.stages(work.track):
        raise RefusedError([f"{stage} is not a stage of the {work.track} track"])
    outputs, passed = [], True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        if stage == PUBLISH:
            commands = [[part.replace("{data}", folder) for part in each] for each in PUBLISH_STEPS]
            if not commands:
                outputs.append("No publish step is defined, so there was nothing to publish.\n")
                print(outputs[-1], end="")
        else:
            command = TASK_CHECKS.get((work.task, stage))
            commands = [list(command)] if command else []
            if not command:
                outputs.append(f"{lifecycle.no_check_line(work.task, stage)}.\n")
                print(outputs[-1], end="")
        for command in commands:
            code, output = runner((sys.executable, *command), root)
            outputs.append(output)
            if code != 0:
                outputs.append(f"{stage} failed: exit code {code}\n")
                print(outputs[-1], end="")
                passed = False
                break
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("".join(outputs), encoding="utf-8")
    return passed


def _last_lines(text: str, count: int = 60) -> str:
    """Keep the end of a long output, where a failure is usually explained."""
    lines = text.splitlines()
    cut = f"... {len(lines) - count} earlier lines left out\n" if len(lines) > count else ""
    return cut + "\n".join(lines[-count:])


def _checked(task: str) -> tuple[str, ...]:
    return tuple(stage for each, stage in TASK_CHECKS if each == task)


def close(sha: str, run_id: int, logs: Path | None, facts: Facts, say: Say = print) -> bool:
    """Report an after-merge run on its sub-issue, and close the sub-issue if every stage passed.

    When that was the request's last open sub-issue, the request is told once. Hidden markers
    make a rerun post nothing it already posted.

    Returns:
        Whether anything changed on GitHub.

    Raises:
        RefusedError: If the run is not the after-merge run for that commit.
    """
    found = merged_work(sha, facts)
    if isinstance(found, str):
        say(f"Nothing to close: {found}.")
        return False
    pull, work = found
    run = facts.run(run_id)
    if lifecycle.accepted_run([run], sha) is None:
        raise RefusedError([f"run {run_id} is not the after-merge run for {sha}"])
    result, _ = lifecycle.outcome(work.track, run.steps)
    outputs = {
        stage: _last_lines((logs / f"{stage}.log").read_text(encoding="utf-8"))
        for stage in AFTER_MERGE
        if logs and (logs / f"{stage}.log").is_file()
    }
    issue = facts.issue(work.number)
    bodies = [each.get("body") or "" for each in issue.get("comments") or ()]
    changed = False
    if lifecycle.result_marker(work.number, sha, result) in "\n".join(bodies):
        say(f"#{work.number} was already told this result.")
    else:
        text = lifecycle.result_comment(
            work, pull, sha, run.steps, outputs, _checked(work.task), run.url
        )
        facts.gh(["issue", "comment", str(work.number), "--body-file", "-"], text)
        say(f"Reported the result on #{work.number}: {result}")
        changed = True
    if result != "passed":
        return show_status(work.number, facts, say) or changed
    if issue.get("state") == "OPEN":
        facts.gh(["issue", "close", str(work.number), "--reason", "completed"], None)
        say(f"Closed #{work.number} as completed")
        changed = True
    else:
        say(f"#{work.number} is already closed.")
    changed = deliver(work, facts, say) or changed
    changed = show_status(work.number, facts, say) or changed
    return unblock(work.number, facts, say) or changed


def unblock(number: int, facts: Facts, say: Say = print) -> bool:
    """Rewrite the status of each open sub-issue that a sub-issue, now done, blocks.

    Returns:
        Whether anything changed on GitHub.
    """
    changed = False
    for node in (facts.issue(number).get("blocking") or {}).get("nodes") or ():
        if facts.issue(node["number"]).get("state") == "OPEN":
            changed = show_status(node["number"], facts, say) or changed
    return changed


def deliver(work: Work, facts: Facts, say: Say = print) -> bool:
    """Tell a request once that its last open sub-issue is done; leave the request open.

    Returns:
        Whether the delivery comment was posted.
    """
    query = ["issue", "list", "--label", WORK_LABEL, "--state", "all", "--limit", "1000"]
    listed = json.loads(facts.gh([*query, "--json", "number,body,state,stateReason"], None))
    mine = [each for each in listed if (read_marker(each["body"]) or (0,))[0] == work.request]
    still_open = [each["number"] for each in mine if each["state"] == "OPEN"]
    still_open = [number for number in still_open if number != work.number]
    if still_open:
        say(
            f"Request #{work.request} still has open work: {', '.join(f'#{n}' for n in still_open)}"
        )
        return False
    comments = facts.issue(work.request).get("comments") or ()
    if lifecycle.delivery_marker(work.request) in "\n".join(c.get("body") or "" for c in comments):
        say(f"Request #{work.request} was already told it is delivered.")
        return False
    delivered, checked, answers = [], {}, {}
    for each in sorted(mine, key=lambda item: item["number"]):
        completed = each["number"] == work.number or each.get("stateReason") == "COMPLETED"
        other = facts.work(each["number"]) if completed else None
        if other is None:
            continue
        latest = [pull for pull in other.pulls if pull.state == "MERGED"]
        last = max(latest, key=lambda p: (p.merged, p.number)) if latest else None
        delivered.append((other, last.number if last else None))
        checked[other.number] = _checked(other.task)
        if last:
            given = lifecycle.spec_answers(last.body, other.questions)
            answers[other.number] = [(q, a) for q, a in given if a]
    text = lifecycle.delivery_comment(work.request, delivered, checked, answers)
    facts.gh(["issue", "comment", str(work.request), "--body-file", "-"], text)
    say(f"Told request #{work.request} that it is delivered; it stays open for the requester.")
    return True


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(description="Check and carry out the stages of request work.")
    parser.add_argument("--root", type=Path, help="repository root (default: this one)")
    commands = parser.add_subparsers(dest="command", required=True)
    check_ = commands.add_parser("check", help="the work check for a pull request")
    check_.add_argument("pull", type=int, help="number of the pull request")
    status_ = commands.add_parser("status", help="print a sub-issue's stages")
    status_.add_argument("issue", type=int, help="number of the sub-issue")
    status_.add_argument("--yes", action="store_true", help="write its status comment")
    find_ = commands.add_parser("find", help="print the sub-issue a merge commit serves")
    find_.add_argument("sha", type=_sha)
    run_ = commands.add_parser("run", help="carry out one after-merge stage")
    run_.add_argument("stage", choices=AFTER_MERGE)
    run_.add_argument("sha", type=_sha)
    run_.add_argument("--log", type=Path, help="also write the output to this file")
    close_ = commands.add_parser("close", help="report an after-merge run and close its work")
    close_.add_argument("sha", type=_sha)
    close_.add_argument("--run", dest="run_id", type=int, required=True, help="the run's id")
    close_.add_argument("--logs", type=Path, help="folder of the stages' output files")
    return parser


def run(args: argparse.Namespace, gh: Gh, runner: Runner) -> int:
    """Run one parsed command and return its exit code."""
    root = args.root or find_repo_root(Path(__file__))
    facts = Facts(gh, read_registry(root))
    if args.command == "check":
        return 0 if check(args.pull, facts) else 1
    if args.command == "status":
        status(args.issue, facts, args.yes)
    elif args.command == "find":
        find(args.sha, facts)
    elif args.command == "run":
        return 0 if carry_out(args.stage, args.sha, root, facts, runner, args.log) else 1
    elif not close(args.sha, args.run_id, args.logs, facts):
        print("Nothing changed: this run was already reported.")
    return 0


def main(argv: Sequence[str] | None = None, gh: Gh = run_gh, runner: Runner = run_command) -> int:
    """Parse the command line and run it."""
    args = build_parser().parse_args(argv)

    def checked_gh(words: Sequence[str], body: str | None) -> str:
        try:
            return gh(words, body)
        except FileNotFoundError as error:
            raise RefusedError(
                ["this needs the gh CLI (https://cli.github.com), signed in"]
            ) from error

    try:
        return run(args, checked_gh, runner)
    except RefusedError as refused:
        print("Refused:", *refused.reasons, sep="\n  ", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(f"gh failed: {(error.stderr or '').strip()}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
