"""Work out where a sub-issue's work stands, and whether a pull request may serve it.

Pure functions only. A sub-issue moves through the stages its task's track sets. Each stage is
worked out from evidence alone: the pull request that names the sub-issue in a ``Work for`` line,
its checks and merge, and the after-merge run on the default branch for that merge. No label, field
or comment decides a stage, so nothing here reads them, and the comments written here are never read
back except to avoid posting the same one twice or to keep one status comment. ``work.py`` gathers
the facts with ``gh``.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from plan_comment import TRUSTED
from protect_main import REQUIRED_CHECKS, WORK_CHECK

PERSISTENT, AD_HOC = "persistent", "ad_hoc"
SPEC, BUILD, CHECK, REVIEW = "spec", "build", "check", "review"
PUBLISH, VERIFY, MONITOR = "publish", "verify", "monitor"
STAGES = {
    PERSISTENT: (SPEC, BUILD, CHECK, REVIEW, PUBLISH, VERIFY, MONITOR),
    AD_HOC: (SPEC, BUILD, CHECK, REVIEW, VERIFY),
}
# The stages the after-merge run carries out, one step each, named after the stage.
AFTER_MERGE = (PUBLISH, VERIFY, MONITOR)
# Stages that run a check the task defines, and what that check is called in a result.
TASK_CHECKED = {VERIFY: "verification check", MONITOR: "monitor check"}
# How each stage is shown.
PASSED, CURRENT, WAITING, BLOCKED = "passed", "current", "waiting", "blocked"
# Only a run of this file, for a push to this branch, counts as evidence after a merge.
WORKFLOW_FILE = ".github/workflows/work-merged.yml"
DEFAULT_BRANCH = "main"
# The heading the sub-issue lists its open questions under, and where they are answered.
QUESTIONS_HEADING = "**Settle before the pull request**"
SPEC_HEADING = "Spec"
SUCCESS = "SUCCESS"
# The account GitHub Actions comments as, which writes the status comment from the workflows.
ACTIONS_AUTHOR = "github-actions"
STATUS_COMMAND = "uv run python analytics-platform/scripts/work.py status"

_WORK_FOR = re.compile(r"^[ \t]*work for #(\d+)[ \t]*$", re.IGNORECASE | re.MULTILINE)
_CLOSING = re.compile(
    r"(?<![\w-])(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)[ \t]*:?[ \t]+"
    r"(?:https://github\.com/[\w.-]+/[\w.-]+/issues/|(?:[\w.-]+/[\w.-]+)?#)(\d+)(?!\d)",
    re.IGNORECASE,
)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t#]*$")
_ITEM = re.compile(r"^[-*][ \t]+(.*)$")
# Who a sub-issue's question is for, as the plan approval writes it before the question itself.
_ADDRESSEE = re.compile(r"^for the [^:]+:\s*", re.IGNORECASE)
# An answer that only says there is none yet, as a draft's spec section may hold.
_PLACEHOLDER = re.compile(
    r"(not (yet )?(answered|settled|known)( yet)?|unanswered|open|pending|waiting( for)?( an)? "
    r"answers?|to be (decided|confirmed|answered)|tb[acd]|todo|\?+)[\s.!]*",
    re.IGNORECASE,
)
_TASK = re.compile(r"^\*\*([a-z0-9-]+)\*\*, domain \*\*", re.MULTILINE)
_MENTION = re.compile(r"@(?=[\w-])")
# Terminal colour and cursor codes, which tools such as dbt print and a comment shows as noise.
_TERMINAL_CODE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


@dataclass(frozen=True)
class Check:
    """One check on a pull request's head commit. ``conclusion`` is empty while it runs."""

    name: str
    conclusion: str = ""
    completed: str = ""


@dataclass(frozen=True)
class Pull:
    """A pull request that names a sub-issue, as GitHub describes it.

    ``state`` is ``OPEN``, ``CLOSED`` or ``MERGED``. ``merged`` is when it was merged, so the latest
    merge can be told apart from earlier ones.
    """

    number: int
    body: str = ""
    state: str = "OPEN"
    draft: bool = False
    merge_commit: str = ""
    merged: str = ""
    checks: tuple[Check, ...] = ()


@dataclass(frozen=True)
class Run:
    """A workflow run, as the Actions API describes it, with its steps' conclusions by name."""

    id: int
    path: str
    event: str
    branch: str
    head_sha: str
    completed: bool = True
    steps: Mapping[str, str] = field(default_factory=dict)
    url: str = ""
    finished: str = ""


@dataclass(frozen=True)
class Work:
    """A sub-issue's facts: who it is, and the evidence of how far its work has come.

    ``pulls`` are every pull request that names it, open, closed or merged. ``runs`` are the
    after-merge runs found for its latest merge; ``accepted_run`` decides which of them count.
    """

    number: int
    track: str
    request: int = 0
    task: str = ""
    title: str = ""
    questions: tuple[str, ...] = ()
    pulls: tuple[Pull, ...] = ()
    runs: tuple[Run, ...] = ()


@dataclass(frozen=True)
class Progress:
    """Where a sub-issue stands: each stage of its track with how it is shown, and what is next.

    ``needs`` says what the first stage that has not passed still needs. ``waiting_for`` names the
    blockers that are not done, with their stage. ``pull`` is the pull request the stages were read
    from, and ``run`` the after-merge run that counted.
    """

    number: int
    track: str
    stages: tuple[tuple[str, str], ...]
    needs: str = ""
    waiting_for: tuple[str, ...] = ()
    pull: int | None = None
    run: Run | None = None
    request: int = 0

    @property
    def done(self) -> bool:
        """Whether every stage of its track has passed."""
        return all(shown == PASSED for _, shown in self.stages)

    @property
    def current(self) -> str:
        """The first stage that has not passed, or nothing once it is done."""
        return next((stage for stage, shown in self.stages if shown != PASSED), "")

    @property
    def finished(self) -> str:
        """When the after-merge run that made it done finished, or nothing."""
        return self.run.finished if self.done and self.run else ""


@dataclass(frozen=True)
class IssueComment:
    """A comment on a sub-issue: its REST id, text, author's login and role on the repository."""

    id: int
    body: str
    author: str = ""
    association: str = ""


@dataclass(frozen=True)
class StatusEdits:
    """What to change so that a sub-issue has exactly one status comment with the wanted text.

    ``create`` adds one, ``edit`` is the comment to rewrite, and ``delete`` the extra ones.
    """

    create: bool = False
    edit: int | None = None
    delete: tuple[int, ...] = ()

    @property
    def nothing(self) -> bool:
        """Whether the status comment is already right."""
        return not (self.create or self.edit is not None or self.delete)


@dataclass(frozen=True)
class Decision:
    """What the work check decided about a pull request.

    ``work`` is the sub-issue it serves, or None when it is not request work. ``passed`` lists what
    it found in order, and ``refusals`` why the check fails.
    """

    work: int | None
    refusals: tuple[str, ...] = ()
    passed: tuple[str, ...] = ()


def stages(track: str) -> tuple[str, ...]:
    """Return the stages of a track, in order.

    Raises:
        ValueError: If the track is not one the task registry allows.
    """
    if track not in STAGES:
        raise ValueError(f"track '{track}' is not {' or '.join(STAGES)}")
    return STAGES[track]


def work_line(number: int) -> str:
    """Return the line a pull request's body holds to serve one sub-issue."""
    return f"Work for #{number}"


def _visible(body: str) -> str:
    """Return a body without its hidden comments and with plain line endings."""
    return _COMMENT.sub("", (body or "").replace("\r\n", "\n"))


def read_work_for(body: str) -> tuple[int, ...]:
    """Return the sub-issues a pull request's ``Work for`` lines name, in order.

    Each line must hold nothing else. Hidden comments are skipped, so a template can explain the
    line without counting as one.
    """
    return tuple(int(number) for number in _WORK_FOR.findall(_visible(body)))


def closing_references(body: str) -> tuple[int, ...]:
    """Return the issues a body would close on merge with a keyword such as ``Closes #12``."""
    return tuple(dict.fromkeys(int(number) for number in _CLOSING.findall(_visible(body))))


def spec_section(body: str) -> str:
    """Return the text under a body's ``Spec`` heading, up to the next heading of its level."""
    lines = _visible(body).split("\n")
    found, level, kept = False, 0, []
    for line in lines:
        heading = _HEADING.match(line)
        if found and heading and len(heading[1]) <= level:
            break
        if found:
            kept.append(line)
        elif heading and heading[2].strip().lower() == SPEC_HEADING.lower():
            found, level = True, len(heading[1])
    return "\n".join(kept).strip()


def read_questions(body: str) -> tuple[str, ...]:
    """Return the open questions a sub-issue lists under ``QUESTIONS_HEADING``, in order."""
    lines = (body or "").replace("\r\n", "\n").split("\n")
    if QUESTIONS_HEADING not in [line.strip() for line in lines]:
        return ()
    start = [line.strip() for line in lines].index(QUESTIONS_HEADING) + 1
    found = []
    for line in lines[start:]:
        item = _ITEM.match(line.strip())
        if item:
            found.append(item[1].strip())
        elif line.strip() or found:
            break
    return tuple(found)


def read_task(body: str) -> str:
    """Return the task a sub-issue's body names on its first line of content, or nothing."""
    match = _TASK.search(body or "")
    return match[1] if match else ""


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def _answers(section: str) -> list[tuple[str, str]]:
    """Read a spec section's list items as their first line and the rest, which answers it."""
    items: list[tuple[str, list[str]]] = []
    for line in section.split("\n"):
        item = _ITEM.match(line)
        if item:
            items.append((item[1], []))
        elif items and line[:1].isspace():
            items[-1][1].append(line.strip())
        elif items and line.strip():
            items.append(("", []))
    return [(first, " ".join(rest)) for first, rest in items]


def spec_answers(body: str, questions: Sequence[str]) -> list[tuple[str, str | None]]:
    """Read the answer a pull request's spec section gives to each open question.

    Each question is repeated as a list item that starts with its text. The answer follows on the
    same line or on the indented lines below it. The item may leave out who the question is for,
    such as ``For the requester:``, since the question says the same without it. An answer that
    only says there is none yet, such as ``Not answered yet.``, is no answer.

    Args:
        body: The pull request's body.
        questions: The questions its sub-issue lists.

    Returns:
        Each question with its answer: ``None`` if the question is not repeated, and an empty
        string if it has no answer.
    """
    items = _answers(spec_section(body))
    answers: list[tuple[str, str | None]] = []
    for question in questions:
        found = [
            (first, rest, form)
            for first, rest in items
            for form in (question, _ADDRESSEE.sub("", question.strip()))
            if form.strip() and _plain(first).startswith(_plain(form))
        ]
        if not found:
            answers.append((question, None))
            continue
        first, rest, form = found[0]
        inline = " ".join(first.split())[len(" ".join(form.split())) :]
        answer = f"{inline.strip(' :-')} {rest}".strip()
        answers.append((question, "" if _PLACEHOLDER.fullmatch(answer) else answer))
    return answers


def spec_problems(body: str, questions: Sequence[str]) -> list[str]:
    """Say which open questions a pull request's spec section leaves missing or unanswered.

    ``spec_answers`` says how a question is repeated and answered.

    Returns:
        One line per question that is missing or has no answer.
    """
    problems = []
    for question, answer in spec_answers(body, questions):
        if answer is None:
            problems.append(f"the spec section does not repeat the question: {question}")
        elif not answer:
            problems.append(f"the spec section does not answer the question: {question}")
    return problems


def accepted_run(runs: Sequence[Run], merge_commit: str) -> Run | None:
    """Return the latest after-merge run that counts as evidence for a merge, or None.

    Only a run of ``WORKFLOW_FILE`` for a push to the default branch counts, and only one whose head
    commit is the merge commit. Only a merge can push to that branch, so no other branch can make
    such a run.
    """
    if not merge_commit:
        return None
    counted = [
        run
        for run in runs
        if run.path.partition("@")[0] == WORKFLOW_FILE
        and run.event == "push"
        and run.branch == DEFAULT_BRANCH
        and run.head_sha == merge_commit
    ]
    return max(counted, key=lambda run: run.id, default=None)


def _latest_merged(pulls: Sequence[Pull]) -> Pull | None:
    merged = [pull for pull in pulls if pull.state == "MERGED"]
    return max(merged, key=lambda pull: (pull.merged, pull.number), default=None)


def _after_merge(track: str, run: Run | None) -> tuple[list[tuple[str, str]], str]:
    """Show the after-merge stages of a track from its run, and say what the first one needs."""
    shown, needs = [], ""
    for stage in [each for each in stages(track) if each in AFTER_MERGE]:
        if needs:
            shown.append((stage, WAITING))
            continue
        result = (run.steps.get(stage, "") if run else "").lower()
        if result == "success":
            shown.append((stage, PASSED))
        elif result in ("failure", "cancelled", "timed_out") or (run and run.completed):
            where = f" in {run.url}" if run and run.url else ""
            outcome = result or "no result"
            needs = f"{stage} ended in {outcome}{where}: fix it in a new pull request for it"
            shown.append((stage, BLOCKED))
        else:
            needs = f"the after-merge run has not finished {stage}"
            shown.append((stage, CURRENT))
    return shown, needs


def _check_needs(pull: Pull, required: Sequence[str]) -> str:
    """Say which required checks on a pull request have not passed, or nothing."""
    results = {check.name: check.conclusion.upper() for check in pull.checks}
    failed = [name for name in required if results.get(name) not in ("", None, SUCCESS)]
    running = [name for name in required if results.get(name, "") == ""]
    parts = [f"failed: {', '.join(failed)}"] if failed else []
    parts += [f"not finished: {', '.join(running)}"] if running else []
    return "; ".join(parts)


def describe_blocker(blocker: Progress, request: int) -> str:
    """Name a blocker that is not done, with its stage, and its request if another one's."""
    where = f"#{blocker.number}"
    if blocker.request and blocker.request != request:
        where = f"#{blocker.number} of request #{blocker.request}"
    shown = dict(blocker.stages).get(blocker.current, "")
    state = f"at {blocker.current}" + (f", {shown}" if shown and shown != CURRENT else "")
    return f"{where}, {state}"


def progress(
    work: Work, blockers: Sequence[Progress] = (), required: Sequence[str] = REQUIRED_CHECKS
) -> Progress:
    """Work out each stage of a sub-issue from its evidence.

    The latest merged pull request decides once its after-merge run passed every remaining stage.
    Until then an open pull request, such as a fix after a failure, is what is shown; without one,
    the latest merge and its run are. Whether the sub-issue is open or closed plays no part.

    Args:
        work: The sub-issue's facts.
        blockers: Where each sub-issue it is blocked by stands.
        required: The checks a pull request needs before it can merge.

    Returns:
        Each stage, shown as passed, current, waiting or blocked, and what is next.
    """
    names = stages(work.track)
    waiting = tuple(describe_blocker(each, work.request) for each in blockers if not each.done)
    common = {"number": work.number, "track": work.track, "request": work.request}
    merged = _latest_merged(work.pulls)
    run = accepted_run(work.runs, merged.merge_commit) if merged else None
    after, after_needs = _after_merge(work.track, run)
    if merged and all(shown == PASSED for _, shown in after):
        done = tuple((stage, PASSED) for stage in names)
        return Progress(**common, stages=done, pull=merged.number, run=run)
    opened = sorted((pull for pull in work.pulls if pull.state == "OPEN"), key=lambda p: p.number)
    if opened:
        pull = opened[0]
        checks = [
            (SPEC, "; ".join(spec_problems(pull.body, work.questions))),
            (BUILD, "it is a draft: mark it ready for review" if pull.draft else ""),
            (
                CHECK,
                f"waiting for {'; '.join(waiting)}" if waiting else _check_needs(pull, required),
            ),
            # The merge is the evidence; whether it needed an approval is the ruleset's to say.
            (REVIEW, "a person to review it, then the merge"),
        ]
        shown, needs = [], ""
        for stage, problem in checks:
            if needs:
                shown.append((stage, WAITING))
            elif problem:
                needs = problem
                shown.append((stage, WAITING if stage == CHECK and waiting else CURRENT))
            else:
                shown.append((stage, PASSED))
        shown += [(stage, WAITING) for stage in names if stage in AFTER_MERGE]
        return Progress(
            **common, stages=tuple(shown), needs=needs, waiting_for=waiting, pull=pull.number
        )
    if merged:
        before = [(stage, PASSED) for stage in names if stage not in AFTER_MERGE]
        return Progress(
            **common,
            stages=(*before, *after),
            needs=after_needs,
            waiting_for=waiting,
            pull=merged.number,
            run=run,
        )
    shown = ((SPEC, CURRENT), *((stage, WAITING) for stage in names[1:]))
    needs = f"a pull request whose body has the line '{work_line(work.number)}'"
    return Progress(**common, stages=shown, needs=needs, waiting_for=waiting)


def decide(
    pull: Pull,
    named: Work | None,
    named_open: bool,
    others: Sequence[int],
    blockers: Sequence[Progress],
) -> Decision:
    """Decide the work check for a pull request.

    A body without a ``Work for`` line passes: it is not request work. Otherwise the check refuses
    more than one such line, an issue that is not an open sub-issue of a request, a closing keyword
    for it, another open pull request for it, an open question left missing or unanswered, and any
    blocker that is not done.

    Args:
        pull: The pull request.
        named: The facts of the sub-issue it names, or None if that issue is not request work.
        named_open: Whether that issue is open.
        others: The other open pull requests that name the same sub-issue.
        blockers: Where each sub-issue it is blocked by stands.
    """
    lines = read_work_for(pull.body)
    if not lines:
        return Decision(None, passed=("no 'Work for' line: it is not request work",))
    if len(set(lines)) > 1:
        named_list = ", ".join(f"#{n}" for n in dict.fromkeys(lines))
        return Decision(lines[0], (f"it names {named_list}: a pull request serves one sub-issue",))
    number = lines[0]
    if named is None or not named_open:
        why = "is closed" if named is not None else "is not a sub-issue of a request"
        return Decision(number, (f"#{number} {why}: name an open sub-issue",))
    refusals, passed = [], [f"it serves #{number}"]
    if number in closing_references(pull.body):
        refusals.append(
            f"it closes #{number} on merge: link it with the line '{work_line(number)}' only, "
            "so it stays open until its work is verified"
        )
    if others:
        names = ", ".join(f"#{n}" for n in sorted(others))
        refusals.append(f"#{number} already has an open pull request: {names}")
    else:
        passed.append("no other open pull request serves it")
    if problems := spec_problems(pull.body, named.questions):
        refusals += problems
    else:
        passed.append("every open question is answered" if named.questions else "no open questions")
    waiting = [describe_blocker(each, named.request) for each in blockers if not each.done]
    refusals += [f"waiting for {each}: it must be done first" for each in waiting]
    if blockers and not waiting:
        passed.append("every blocker is done")
    return Decision(number, tuple(refusals), tuple(passed))


def unchecked(track: str, checked: Sequence[str]) -> tuple[str, ...]:
    """Return the stages of a track that run a task check the task does not define.

    Args:
        track: The sub-issue's track.
        checked: The stages for which its task defines a check.
    """
    return tuple(s for s in stages(track) if s in TASK_CHECKED and s not in checked)


def no_check_line(task: str, stage: str) -> str:
    """Say that a task defines no check for a stage, as a result reports it."""
    return f"`{task}` defines no {TASK_CHECKED[stage]}, so {stage} passed without one"


def result_marker(issue: int, sha: str, outcome: str) -> str:
    """Return the hidden line a result comment ends with, so a rerun does not post it again."""
    return f"<!-- work-result: {issue}/{sha} {outcome} -->"


def delivery_marker(request: int) -> str:
    """Return the hidden line the delivery comment ends with, so it is posted once."""
    return f"<!-- work-delivered: {request} -->"


def outcome(track: str, steps: Mapping[str, str]) -> tuple[str, tuple[tuple[str, str], ...]]:
    """Read the after-merge steps of a track: the first that failed, and each one's conclusion.

    Returns:
        ``passed`` or ``failed-<stage>``, and each after-merge stage with its conclusion, or
        ``skipped`` when it did not run.
    """
    results = tuple(
        (stage, (steps.get(stage) or "skipped").lower())
        for stage in stages(track)
        if stage in AFTER_MERGE
    )
    failed = next((stage for stage, result in results if result != "success"), "")
    return (f"failed-{failed}" if failed else "passed"), results


def plain_output(text: str) -> str:
    """Return a command's output without terminal colour codes, as a comment should show it."""
    return _TERMINAL_CODE.sub("", text)


def _fenced(text: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{text.rstrip()}\n{fence}"


def _safe(text: str) -> str:
    """Keep a comment from mentioning anyone or holding a hidden line of its own."""
    return _MENTION.sub("", text).replace("<!--", "&lt;!--")


def result_comment(
    work: Work,
    pull: int,
    sha: str,
    steps: Mapping[str, str],
    outputs: Mapping[str, str],
    checked: Sequence[str] = (),
    url: str = "",
) -> str:
    """Write the comment that gives the result of each after-merge stage on a sub-issue.

    It names each stage that passed without a task check, mentions nobody, and ends with a hidden
    marker for the sub-issue, commit and outcome.

    Args:
        work: The sub-issue.
        pull: The merged pull request.
        sha: Its merge commit.
        steps: Each after-merge step's conclusion, by stage.
        outputs: The output of each step that ran, by stage.
        checked: The stages for which the task defines a check.
        url: The run's address.
    """
    result, results = outcome(work.track, steps)
    heading = (
        "**Work result: passed.** Every stage passed, so this sub-issue is done."
        if result == "passed"
        else f"**Work result: failed at {result.removeprefix('failed-')}.** This sub-issue stays "
        "open and blocks the work that waits for it. Fix it in a new pull request with the line "
        f"'{work_line(work.number)}'."
    )
    run = f" in [the after-merge run]({url})" if url else ""
    lines = [heading, "", f"Merged by #{pull} as {sha[:12]}{run}.", ""]
    missing = unchecked(work.track, checked)
    for stage, conclusion in results:
        note = (
            f": {no_check_line(work.task, stage)}"
            if stage in missing and conclusion == "success"
            else ""
        )
        lines.append(f"- {stage}: {conclusion}{note}")
    for stage, _ in results:
        if outputs.get(stage, "").strip():
            lines += [
                "",
                f"<details><summary>{stage} output</summary>",
                "",
                _fenced(plain_output(outputs[stage])),
                "",
                "</details>",
            ]
    text = _safe("\n".join(lines))
    return f"{text}\n\n{result_marker(work.number, sha, result)}\n"


def delivery_comment(
    request: int,
    delivered: Sequence[tuple[Work, int | None]],
    checked: Mapping[int, Sequence[str]],
    answers: Mapping[int, Sequence[tuple[str, str]]] | None = None,
) -> str:
    """Write the comment that tells a request its last sub-issue is done.

    It lists each sub-issue and the pull request that delivered it, the answers its spec gave to
    the open questions, so the requester sees what was settled without opening each pull request,
    and each stage that passed with no task check, and asks for the request to be closed once the
    requester agrees. It mentions nobody, and ends with a hidden marker so it is posted once.

    Args:
        request: The request issue.
        delivered: Each sub-issue closed as completed, with its latest merged pull request.
        checked: For each sub-issue, the stages for which its task defines a check.
        answers: For each sub-issue, each open question with the answer its pull request gave.
    """
    lines = ["**Request delivered.** Every sub-issue of this request is done.", ""]
    for work, pull in delivered:
        by = f", by #{pull}" if pull else ""
        lines.append(f"- #{work.number} {work.title}{by}".rstrip())
    settled = [
        line
        for work, _ in delivered
        for question, answer in (answers or {}).get(work.number, ())
        for line in (f"- #{work.number}: {' '.join(question.split())}", f"  - {answer}")
    ]
    if settled:
        lines += ["", "Open questions, as the pull requests answered them:", "", *settled]
    gaps = [
        f"- #{work.number}: {', '.join(missing)}, as `{work.task}` defines no check for them"
        for work, _ in delivered
        if (missing := unchecked(work.track, checked.get(work.number, ())))
    ]
    if gaps:
        lines += ["", "These stages passed without a task check:", "", *gaps]
    lines += ["", "Close this request once the requester agrees that it is met."]
    return f"{_safe(chr(10).join(lines))}\n\n{delivery_marker(request)}\n"


def describe(progress: Progress) -> list[str]:
    """Print a sub-issue's progress as lines: its track, each stage, and what is next."""
    lines = [f"#{progress.number}, {progress.track.replace('_', ' ')} track"]
    if progress.pull:
        lines[0] += f", pull request #{progress.pull}"
    lines += [f"  {stage}: {shown}" for stage, shown in progress.stages]
    if progress.done:
        lines.append("Done: every stage passed.")
    elif progress.needs:
        lines.append(f"Next, {progress.current} needs: {progress.needs}")
    lines += [f"Waiting for {each}" for each in progress.waiting_for]
    return lines


def stale_check(pull: Pull, blockers: Sequence[Progress]) -> str:
    """Say when a pull request's work check failed before its blockers became done, or nothing.

    The check runs again only when the pull request changes, so it must be pushed or edited.
    """
    if not blockers or any(not each.done for each in blockers):
        return ""
    work = [check for check in pull.checks if check.name == WORK_CHECK]
    if not work or work[0].conclusion.upper() == SUCCESS or not work[0].completed:
        return ""
    latest = max(each.finished for each in blockers)
    if latest and work[0].completed < latest:
        return (
            "The work check ran before every blocker was done: push to the pull request or edit "
            "its body to run it again."
        )
    return ""


def status_marker(issue: int) -> str:
    """Return the hidden line a sub-issue's status comment ends with, so it can be found again."""
    return f"<!-- work-status: {issue} -->"


def status_notes(progress: Progress, blockers: Sequence[Progress], pull: Pull | None) -> list[str]:
    """Say what a status adds once its blockers are done: that it can go ahead, and any stale check.

    Args:
        progress: Where the sub-issue stands.
        blockers: Where each sub-issue it is blocked by stands.
        pull: The open pull request the stages were read from, with its checks, or None.
    """
    if progress.done or not blockers or progress.waiting_for:
        return []
    notes = ["Every sub-issue this one waited for is done, so it can go ahead."]
    if pull and (stale := stale_check(pull, blockers)):
        notes.append(stale)
    return notes


def status_comment(progress: Progress, notes: Sequence[str] = ()) -> str:
    """Write a sub-issue's status comment from its progress.

    It holds nothing but the evidence, and no time, so the same evidence always gives the same text
    and a rerun edits nothing. It mentions nobody and ends with ``status_marker``.

    Args:
        progress: Where the sub-issue stands, as ``progress`` works it out.
        notes: Lines to add after what is next, such as from ``status_notes``.
    """
    if progress.done:
        heading = "**Work status: done.** Every stage passed."
    else:
        shown = dict(progress.stages)[progress.current]
        heading = f"**Work status: at {progress.current}, {shown}.**"
    track = f"{progress.track.replace('_', ' ').capitalize()} track"
    track += f", pull request #{progress.pull}." if progress.pull else ", no pull request yet."
    lines = [heading, "", track, ""]
    lines += [f"- {stage}: {shown}" for stage, shown in progress.stages]
    after = []
    if not progress.done and progress.needs:
        after.append(f"Next, {progress.current} needs: {progress.needs}")
    after += [f"Waiting for {each}" for each in progress.waiting_for]
    after += list(notes)
    if after:
        lines += ["", *after]
    lines += [
        "",
        "_The work check and the after-merge run rewrite this comment from the evidence. No stage "
        "is read from it, so editing it changes nothing. It is not rewritten when other checks or "
        f"reviews finish: for the latest, run `{STATUS_COMMAND} {progress.number}`._",
    ]
    return f"{_safe(chr(10).join(lines))}\n\n{status_marker(progress.number)}\n"


def _same(left: str, right: str) -> bool:
    return left.replace("\r\n", "\n").strip() == right.replace("\r\n", "\n").strip()


def status_edits(issue: int, comments: Sequence[IssueComment], text: str) -> StatusEdits:
    """Decide how to leave a sub-issue with exactly one status comment that says ``text``.

    A comment counts only if it holds the sub-issue's marker and was written by GitHub Actions or by
    someone with a role on the repository; anyone else's is never touched. The oldest counted
    comment is kept and rewritten only if it differs, and the others, which a cancelled or
    concurrent run can leave, are deleted.

    Args:
        issue: The sub-issue.
        comments: Its comments, in any order.
        text: The status comment it should have.
    """
    marker = status_marker(issue)
    counted = sorted(
        (
            each
            for each in comments
            if marker in each.body
            and (each.author == ACTIONS_AUTHOR or each.association in TRUSTED)
        ),
        key=lambda each: each.id,
    )
    if not counted:
        return StatusEdits(create=True)
    kept, extra = counted[0], tuple(each.id for each in counted[1:])
    return StatusEdits(edit=None if _same(kept.body, text) else kept.id, delete=extra)
