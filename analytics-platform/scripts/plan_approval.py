"""Decide whether a plan is approved, and what its sub-issues must look like.

Pure functions only. An approval is a comment naming one version of a plan by the start of its
fingerprint. A plan counts as approved once a code owner of every domain with work has approved
it. Each work item becomes one sub-issue, found again later by a hidden marker, so that reruns and
revised plans change only what differs.
"""

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from brief_format import normalize
from lifecycle import QUESTIONS_HEADING, stages, work_line
from plan_checks import Review, overlaps
from plan_comment import APPROVE, SHORT_FINGERPRINT, Comment, Posted, Request, brief_fingerprint
from plan_format import Plan, Question, WorkItem
from registry import Registry
from request_issue import LABEL

_APPROVAL = re.compile(rf"{re.escape(APPROVE)} ([0-9a-f]{{{SHORT_FINGERPRINT}}})")
_MARKER = re.compile(r"<!-- request-work: (\d+)/([a-z0-9-]+) ([0-9a-f]{64}) -->")
# Hidden lines that say a sub-issue was already told something, so a rerun does not repeat it.
_NOTE = re.compile(r"<!-- request-(?:work-note|closed): [a-z0-9/-]+ -->")
_MENTION = re.compile(r"@(?=[\w-])")
# Stands for the sub-issue's number in its body until the issue exists and has one.
NUMBER_PLACEHOLDER = "<number of this sub-issue>"
# What creation does with one work item. The table in the design explains each.
CREATE, LINK, UPDATE, CLOSE, REPORT, DONE = "create", "link", "update", "close", "report", "done"
# What a run ended in, for its reply on the request.
CHANGED, UNCHANGED, NOTHING_TO_BUILD, REFUSED, CLOSED = (
    "changed",
    "unchanged",
    "nothing to build",
    "refused",
    "closed",
)
_HEADINGS = {
    CHANGED: "**Plan approval: done.** The sub-issues now follow the approved plan.",
    UNCHANGED: (
        "**Plan approval: nothing changed.** Every sub-issue already follows the approved plan."
    ),
    NOTHING_TO_BUILD: (
        "**Plan approval: nothing to build.** The plan is approved, and the request is met as it "
        "is: close it once the requester agrees."
    ),
    REFUSED: "**Plan approval: refused.** Nothing was created or changed, for these reasons.",
    CLOSED: (
        "**Request closed.** Its open sub-issues were handled as below. Reopening the request "
        "reopens none of them."
    ),
}


@dataclass(frozen=True)
class Verdict:
    """Whether a plan may be turned into sub-issues, and why not.

    ``refusals`` stop creation. ``notes`` are approvals that did not count, with the reason, as
    lines to print. ``counted`` holds the URLs of the approvals that counted, and ``uncounted`` the
    URL and reason of each that did not, so a run can say what became of the comment that started
    it.
    """

    refusals: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    counted: tuple[str, ...] = ()
    uncounted: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SubIssue:
    """A sub-issue that exists, as GitHub describes it.

    ``request`` and ``item`` come from its marker. ``blocked_by`` lists issue numbers, and
    ``notes`` the hidden lines of the notes its comments already hold.
    """

    number: int
    request: int
    item: str
    fingerprint: str
    open: bool
    parent: int | None = None
    blocked_by: tuple[int, ...] = ()
    open_pull_request: bool = False
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Step:
    """What creation does for one work item, or for one sub-issue that is no longer planned.

    ``blocked_by`` names the items it waits for, and ``also_blocked_by`` issue numbers of other
    requests' work. ``issue`` is the existing sub-issue, if any. ``note`` is a comment to post on
    it, or nothing if it was already told.
    """

    action: str
    item: str
    title: str = ""
    body: str = ""
    blocked_by: tuple[str, ...] = ()
    also_blocked_by: tuple[int, ...] = ()
    issue: SubIssue | None = None
    reason: str = ""
    note: str = ""


def read_approval(body: str) -> str | None:
    """Return the fingerprint start an approval comment names, or None if it is not one.

    Only the first line counts, and it must hold nothing else, so a reason can follow below it.
    """
    first = normalize(body).strip().partition("\n")[0].strip()
    match = _APPROVAL.fullmatch(first)
    return match.group(1) if match else None


def judge(
    request: Request, posted: Posted, earlier: Sequence[Posted], registry: Registry, main: str
) -> Verdict:
    """Decide whether the current plan of a request is approved.

    Args:
        request: The request issue with its comments, oldest first.
        posted: Its current plan, with the comment it was read from.
        earlier: Its earlier plans, to recognize approvals of an older version.
        registry: Parsed registries of the default branch, which name the code owners.
        main: The brief's main domain, which approves a plan with nothing to build.
    """
    if posted.plan.blockers:
        return Verdict(("the plan is blocked: plan the request again once the data has a source",))
    if posted.stamp.brief != brief_fingerprint(request.body):
        return Verdict(("the brief changed after the plan was posted: post a new plan for it",))
    domains = list(dict.fromkeys(item.domain for item in posted.plan.work)) or [main]
    owners = {slug: _people(registry.domains[slug].code_owners) for slug in domains}
    refusals = [
        f"'{slug}' has only team code owners, whose approval cannot be confirmed"
        for slug, people in owners.items()
        if not people
    ]
    older = {each.fingerprint[:SHORT_FINGERPRINT]: each.stamp.version for each in earlier}
    start = request.comments.index(posted.comment) + 1 if posted.comment in request.comments else 0
    approved, counted, uncounted = set(), [], []
    for comment in request.comments[start:]:
        named = read_approval(comment.body)
        if named is None:
            continue
        reason = _uncounted(comment, named, posted, older, owners)
        if reason:
            uncounted.append((comment.url, reason))
        else:
            counted.append(comment.url)
            author = comment.author.lower()
            approved |= {slug for slug, people in owners.items() if author in people}
    waiting = [slug for slug in domains if slug not in approved and owners[slug]]
    refusals += [
        f"'{slug}' still needs an approval from {', '.join(sorted(owners[slug]))}"
        for slug in waiting
    ]
    notes = tuple(f"{url or 'an approval'} does not count: {why}" for url, why in uncounted)
    return Verdict(tuple(refusals), notes, tuple(counted), tuple(uncounted))


def _people(handles: Sequence[str]) -> set[str]:
    """Return the logins of code owners who are people, in lower case. Teams contain a slash."""
    return {handle.removeprefix("@").lower() for handle in handles if "/" not in handle}


def _uncounted(
    comment: Comment,
    named: str,
    posted: Posted,
    older: Mapping[str, int],
    owners: Mapping[str, set[str]],
) -> str:
    """Say why an approval does not count, or return nothing if it does."""
    if comment.edited:
        return "it was edited after it was posted"
    if named != posted.fingerprint[:SHORT_FINGERPRINT]:
        if named in older:
            return f"it approves plan {older[named]}, and plan {posted.stamp.version} is current"
        return f"it names no plan of this request; plan {posted.stamp.version} is current"
    if not any(comment.author.lower() in people for people in owners.values()):
        return f"@{comment.author} is not a code owner of {', '.join(owners)}"
    return ""


def trigger_line(request: Request, posted: Posted, verdict: Verdict, trigger: int) -> str:
    """Say what became of the comment that started a run, for the start of its reply.

    The comment is found by its id, which GitHub puts at the end of its URL. Its text is never
    quoted. When it did not count but another approval did, that is said too, so the reply does
    not read as if this comment counted.

    Args:
        request: The request issue with its comments, oldest first.
        posted: Its current plan.
        verdict: What ``judge`` decided about the plan.
        trigger: The id of the comment that started the run.

    Returns:
        One sentence, or nothing if the verdict did not get as far as reading approvals.
    """
    version = posted.stamp.version
    found = [each for each in request.comments if each.url.endswith(f"#issuecomment-{trigger}")]
    if not found:
        return "The comment that started this run is no longer there, so it was not checked."
    comment = found[0]
    this = f"[The comment that started this run]({comment.url})"
    if read_approval(comment.body) is None:
        return (
            f"{this} is not an approval: its first line must hold `{APPROVE}` and the "
            f"{SHORT_FINGERPRINT} characters the plan comment shows, and nothing else."
        )
    if posted.comment in request.comments and request.comments.index(
        comment
    ) < request.comments.index(posted.comment):
        return f"{this} does not count: it was posted before plan {version}."
    if comment.url in verdict.counted:
        return f"{this} counted."
    reasons = [why for url, why in verdict.uncounted if url == comment.url]
    if not reasons:
        return ""
    approved = verdict.counted and not verdict.refusals
    others = f" Another comment approves plan {version}, so the run went on." if approved else ""
    return f"{this} does not count: {reasons[0]}.{others}"


def render(
    item: WorkItem, posted: Posted, review: Review, track: str, number: int | None = None
) -> tuple[str, str]:
    """Write the title and body of an item's sub-issue.

    The marker's fingerprint covers the title and what describes the work, not the version, link,
    track or how to link a pull request, so a new version of the plan that leaves the item alone
    does not change it.

    Args:
        item: The work item.
        posted: The approved plan.
        review: Its order, blockers and flags.
        track: The track of the item's task, which sets its stages.
        number: The sub-issue's number, once it has one; until then the ``Work for`` line holds
            ``NUMBER_PLACEHOLDER``, which ``numbered`` replaces.
    """
    content = _content(item, posted.plan, review)
    fingerprint = hashlib.sha256(normalize(f"{item.title}\n{content}").encode()).hexdigest()
    link = posted.comment.url if posted.comment and posted.comment.url else "on the request"
    head = f"Part of #{posted.stamp.issue}, plan {posted.stamp.version}: {link}"
    how = _lifecycle(track, bool(_questions_for(item, posted.plan)))
    marker = f"<!-- request-work: {posted.stamp.issue}/{item.id} {fingerprint} -->"
    body = f"{head}\n\n{content}\n\n{how}\n\n{marker}\n"
    return item.title, numbered(body, number) if number is not None else body


def _lifecycle(track: str, questions: bool) -> str:
    """Say what the sub-issue's track is, and how a pull request links to it."""
    names = stages(track)
    listed = f"{', '.join(names[:-1])} and {names[-1]}"
    lines = [
        f"**Track:** {track.replace('_', ' ')}, so its stages are {listed}.",
        "",
        "Link its pull request with this line in the pull request's body, and no closing keyword "
        "such as `Closes`, so that this sub-issue stays open until its work is verified:",
        "",
        "```",
        f"Work for #{NUMBER_PLACEHOLDER}",
        "```",
    ]
    if questions:
        lines += [
            "",
            f"Answer each question under {QUESTIONS_HEADING} in the pull request's spec section: "
            "repeat it as a list item, with its answer on the same line or indented below it.",
        ]
    return "\n".join(lines)


def numbered(body: str, number: int) -> str:
    """Put a sub-issue's own number in the ``Work for`` line of its body."""
    return body.replace(f"Work for #{NUMBER_PLACEHOLDER}", work_line(number))


def _content(item: WorkItem, plan: Plan, review: Review) -> str:
    flags = ", ".join(f"`{flag}`" for flag in review.flags.get(item.id, ()))
    lines = [f"**{item.task}**, domain **{item.domain}**" + (f". Flags: {flags}" if flags else "")]
    facts = [
        ("Adds", item.adds),
        ("Changes", item.changes),
        ("Also affects", review.affects.get(item.id, ())),
        ("Diagnoses", item.diagnoses),
        ("People enter data in", item.records),
        ("Reads", item.reads),
        ("Reads as it is today", item.reads_current),
    ]
    lines += ["", *(f"- {label}: {_names(names)}" for label, names in facts if names)]
    lines += [f"- {label}: {text}" for label, text in _model_facts(item) if text]
    if item.definitions:
        lines += ["", "**Definitions**", ""]
        lines += [f"- **{each.term}:** {each.means}" for each in item.definitions]
    questions = _questions_for(item, plan)
    if questions:
        lines += ["", QUESTIONS_HEADING, ""]
        lines += [f"- For the {each.to}: {each.ask}" for each in questions]
    return "\n".join(lines)


def _questions_for(item: WorkItem, plan: Plan) -> list[Question]:
    """Return the plan's questions whose answer this item's pull request needs."""
    return [each for each in plan.questions if not each.about or item.id in each.about]


def _model_facts(item: WorkItem) -> list[tuple[str, str]]:
    return [
        ("One row is", item.row.rstrip(".")),
        ("Keys", ", ".join(item.keys)),
        ("Joins", ", ".join(item.joins)),
        ("Data described in", f"`{item.described_in}`" if item.described_in else ""),
    ]


def _names(names: Sequence[str]) -> str:
    return ", ".join(f"`{name}`" for name in names)


def read_marker(body: str) -> tuple[int, str, str] | None:
    """Return the request, item and fingerprint a sub-issue's marker holds, or None."""
    match = _MARKER.search(normalize(body))
    return (int(match.group(1)), match.group(2), match.group(3)) if match else None


def shared_issues(
    plan: Plan, delivered: Mapping[str, int]
) -> tuple[dict[str, tuple[int, ...]], list[str]]:
    """Work out which items wait for other requests' sub-issues.

    Args:
        plan: The approved plan.
        delivered: For each name under ``shared``, the sub-issue of the other request that adds it.

    Returns:
        The issue numbers each item waits for, and a refusal for each shared name without one.
    """
    missing = [
        f"#{each.issue} must be approved and its sub-issues created first: it delivers {each.name}"
        for each in plan.shared
        if each.name not in delivered
    ]
    waits = {}
    for item in plan.work:
        names = (*item.reads, *item.reads_current)
        found = {
            number for name, number in delivered.items() if any(overlaps(name, n) for n in names)
        }
        waits[item.id] = tuple(sorted(found))
    return waits, missing


def steps(
    posted: Posted,
    review: Review,
    existing: Sequence[SubIssue],
    waits: Mapping[str, tuple[int, ...]],
    tracks: Mapping[str, str],
) -> list[Step]:
    """Work out what to do for each item of an approved plan, and for sub-issues it dropped.

    Args:
        posted: The approved plan.
        review: Its order, blockers and flags as posted.
        existing: Sub-issues of this request found by their markers.
        waits: Other requests' sub-issues each item waits for.
        tracks: The track of each task, by its slug.

    Returns:
        One step per item in order, then one per open sub-issue no longer planned.
    """
    found = {each.item: each for each in existing if each.request == posted.stamp.issue}
    result = []
    for item in review.order:
        issue = found.get(item.id)
        number = issue.number if issue else None
        title, body = render(item, posted, review, tracks[item.task], number)
        fingerprint = read_marker(body)[2]
        issue = found.pop(item.id, None)
        blocked = review.blocked_by.get(item.id, ())
        common = {"item": item.id, "title": title, "body": body, "issue": issue}
        extra = {"blocked_by": blocked, "also_blocked_by": waits.get(item.id, ())}
        if issue is None:
            result.append(Step(CREATE, **common, **extra))
        elif not issue.open:
            result.append(Step(DONE, **common, reason="it is closed"))
        elif issue.fingerprint == fingerprint:
            result.append(Step(LINK, **common, **extra))
        elif issue.open_pull_request:
            reason = "it changed in this version, but a pull request for it is open"
            note = _work_note(posted, issue, "changes")
            result.append(Step(REPORT, **common, reason=reason, note=note))
        else:
            result.append(Step(UPDATE, **common, **extra))
    for name, issue in found.items():
        if not issue.open:
            continue
        if issue.open_pull_request:
            reason = "this version drops it, but a pull request for it is open"
            note = _work_note(posted, issue, "drops")
            result.append(Step(REPORT, name, issue=issue, reason=reason, note=note))
        else:
            result.append(Step(CLOSE, name, issue=issue))
    return result


def _work_note(posted: Posted, issue: SubIssue, does: str) -> str:
    """Tell a sub-issue with open work what the new version does to it, unless it was told."""
    request, version = posted.stamp.issue, posted.stamp.version
    marker = f"<!-- request-work-note: {request}/plan-{version} -->"
    if marker in issue.notes:
        return ""
    return (
        f"Plan {version} of #{request} {does} this work, but a pull request for it is open, so "
        "this sub-issue was left as it is. A person decides what happens to the pull request and "
        f"to this sub-issue.\n\n{marker}\n"
    )


def read_notes(bodies: Sequence[str]) -> tuple[str, ...]:
    """Return the hidden lines of the notes that some comments hold, in order."""
    return tuple(found for body in bodies for found in _NOTE.findall(normalize(body)))


def closing_steps(request: Request, existing: Sequence[SubIssue]) -> tuple[list[str], list[Step]]:
    """Work out what closing a request does to its sub-issues.

    Open sub-issues are closed as not planned, as nothing is left to build for them. One with an
    open pull request is left for a person and told once. Closed ones are left out, so running it
    again does nothing.

    Args:
        request: The request issue, which must be closed.
        existing: Sub-issues found by their markers.

    Returns:
        Why it cannot be done, or nothing and one step per open sub-issue, by number.
    """
    where = f"issue #{request.number}"
    refusals = []
    if request.state == "OPEN":
        refusals.append(f"{where} is open: its sub-issues are closed only when it is closed")
    if LABEL not in request.labels:
        refusals.append(f"{where} has no '{LABEL}' label, so it is not a request")
    if refusals:
        return refusals, []
    marker = f"<!-- request-closed: {request.number} -->"
    result = []
    mine = [each for each in existing if each.request == request.number and each.open]
    for issue in sorted(mine, key=lambda each: each.number):
        if not issue.open_pull_request:
            note = f"Request #{request.number} was closed, so this work is no longer planned."
            result.append(Step(CLOSE, issue.item, issue=issue, note=note))
        elif marker not in issue.notes:
            note = (
                f"Request #{request.number} was closed, but a pull request for this work is open, "
                f"so this sub-issue was left open. A person decides what happens to both.\n\n"
                f"{marker}\n"
            )
            result.append(Step(REPORT, issue.item, issue=issue, note=note))
    return [], result


def reply(outcome: str, lines: Sequence[str], lead: str = "") -> str:
    """Write the comment that tells the request what a run did, or why it refused.

    It mentions nobody: handles lose their ``@``. Its first line is a fixed heading, so it is never
    read as an approval, and it holds no hidden comment, so it is never read as a plan. An indented
    line is nested under the one before it, as the run printed it.

    Args:
        outcome: One of ``CHANGED``, ``UNCHANGED``, ``NOTHING_TO_BUILD``, ``REFUSED``, ``CLOSED``.
        lines: What the run reported, in order.
        lead: A sentence to put before the list, such as what became of the triggering comment.
    """
    items = [
        f"{'  ' if line[:1].isspace() else ''}- {line.strip()}" for line in lines if line.strip()
    ]
    parts = [_HEADINGS[outcome], "", *([lead.strip(), ""] if lead.strip() else []), *items]
    text = "\n".join(parts).rstrip() + "\n"
    return _MENTION.sub("", text).replace("<!--", "&lt;!--")


def describe_links(parent: int | None, add: Sequence[int], remove: Sequence[int]) -> str:
    """Say which links of a sub-issue were repaired, from what ``link_changes`` found.

    Args:
        parent: The request it was made a sub-issue of, or None if its parent was already right.
        add: Issues it is now blocked by.
        remove: Issues it is no longer blocked by.
    """
    parts = [f"made it a sub-issue of #{parent}"] if parent is not None else []
    parts += [f"now blocked by {', '.join(f'#{n}' for n in add)}"] if add else []
    parts += [f"no longer blocked by {', '.join(f'#{n}' for n in remove)}"] if remove else []
    return "; ".join(parts)


def link_changes(
    issue: SubIssue, parent: int, wanted: Sequence[int]
) -> tuple[bool, tuple[int, ...], tuple[int, ...]]:
    """Say how an existing sub-issue's links differ from what the plan wants.

    Returns:
        Whether its parent must be set, and the blocking issues to add and to remove.
    """
    have, want = set(issue.blocked_by), set(wanted)
    return issue.parent != parent, tuple(sorted(want - have)), tuple(sorted(have - want))
