"""Write a plan as a comment on its request issue, and read plans back from comments.

Pure functions only. The comment holds the data it was written from, and a fingerprint of everything
a reviewer sees. Reading it back repeats the rendering, so nobody can approve one thing and get
another.
"""

import hashlib
import io
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from brief_format import normalize, validate_brief
from plan_checks import Review
from plan_format import (
    DIFFERS,
    KNOWN_PROBLEM,
    Plan,
    Question,
    WorkItem,
    read_plan,
    to_data,
)
from registry import Registry
from request_issue import (
    CLARIFICATION_LABEL,
    LABEL,
    fingerprint_marker,
    list_gaps,
    needs_clarification,
    read_brief,
)
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

# GitHub refuses longer comments.
LONGEST_COMMENT = 65_536
# GitHub's words for someone who was given a role on the repository or its organization.
TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
# What a code owner comments to approve a plan, followed by the start of its fingerprint.
APPROVE = "/approve-plan"
SHORT_FINGERPRINT = 12
# What to ask ``gh`` for to read a request with ``read_request``.
REQUEST_FIELDS = "number,title,body,state,labels,comments"
_MARKER = "<!-- request-plan: "
_MARKER_END = " -->"
_DATA_START = "<details><summary>Plan data, read by scripts</summary>\n\n```yaml\n"
_DATA_END = "```\n\n</details>\n"


@dataclass(frozen=True)
class Stamp:
    """What a posted plan answers, and what it was checked against."""

    version: int
    issue: int
    brief: str
    commit: str


@dataclass(frozen=True)
class Comment:
    """A comment on an issue.

    ``association`` is the author's relation to the repository, ``author`` their login without the
    ``@``, ``created`` when it was posted and ``edited`` whether it was changed since.
    """

    association: str
    body: str
    url: str = ""
    author: str = ""
    created: str = ""
    edited: bool = False


@dataclass(frozen=True)
class Posted:
    """A plan read back from a comment, with the order and flags it was posted with.

    ``comment`` is the comment it was read from, once it is known.
    """

    stamp: Stamp
    plan: Plan
    review: Review
    fingerprint: str
    comment: Comment | None = None


@dataclass(frozen=True)
class Request:
    """A request issue with its comments, oldest first."""

    number: int
    title: str
    body: str
    state: str = "OPEN"
    labels: tuple[str, ...] = ()
    comments: tuple[Comment, ...] = ()


def read_request(data: Mapping) -> Request:
    """Turn what ``gh issue view --json`` with ``REQUEST_FIELDS`` says into a request."""
    return Request(
        data["number"],
        data["title"],
        data["body"],
        data["state"],
        tuple(label["name"] for label in data["labels"]),
        tuple(
            Comment(
                item["authorAssociation"],
                item["body"],
                item["url"],
                (item.get("author") or {}).get("login", ""),
                item.get("createdAt", ""),
                bool(item.get("includesCreatedEdit")),
            )
            for item in data["comments"]
        ),
    )


def brief_fingerprint(body: str) -> str:
    """Return the identifier of the brief that an issue holds now."""
    return fingerprint_marker(read_brief(body)).split()[2]


def refusals(request: Request, registry: Registry) -> list[str]:
    """Say why a request cannot be planned, and what to do about it. Empty if it can."""
    found = []
    where = f"issue #{request.number}"
    if request.state != "OPEN":
        found.append(f"{where} is closed: reopen it to plan it")
    if LABEL not in request.labels:
        found.append(f"{where} has no '{LABEL}' label, so nobody has accepted it as a request")
    text = read_brief(request.body)
    if not text.strip():
        return [*found, f"{where} holds no brief: create requests with briefs.py"]
    labeled = CLARIFICATION_LABEL in request.labels
    return found + brief_refusals(text, registry, where, labeled, request.number)


def brief_refusals(
    text: str,
    registry: Registry,
    where: str = "the brief",
    labeled: bool = False,
    issue: int | None = None,
) -> list[str]:
    """Say why a brief cannot be planned. Empty if it can.

    Args:
        text: The brief.
        registry: Parsed registries.
        where: What to call it in messages.
        labeled: Whether its issue is still marked as needing clarification.
        issue: The issue that holds it, to name the commands that update it there.
    """
    brief, problems = validate_brief(text, registry)
    if problems:
        return [f"{where}: {problem}" for problem in problems]
    if needs_clarification(brief):
        script = "uv run python analytics-platform/scripts/briefs.py"
        steps = (
            f"Fetch it with '{script} fetch {issue} <file>', write in what is settled and check "
            f"it with '{script} validate <file>'. '{script} update {issue} <file>' shows the "
            f"change without making it, and "
            f"'{script} update {issue} <file> --yes' makes it, which also removes the "
            f"'{CLARIFICATION_LABEL}' label."
            if issue is not None
            else "Write in what is settled before planning it."
        )
        return [
            f"{where} is too vague to plan. Settle what is needed with the requester. {steps} "
            "Not known:",
            *(f"  {gap}" for gap in list_gaps(brief)),
        ]
    if labeled:
        return [
            f"{where} is still labeled '{CLARIFICATION_LABEL}': if its brief is settled, remove "
            "the label"
        ]
    return []


def reviewers(plan: Plan, domains: Sequence[str], registry: Registry) -> tuple[str, ...]:
    """Return who should review a plan, once each.

    Args:
        plan: The plan.
        domains: The brief's domains, the main one first.
        registry: Parsed registries, which say who the code owners are.
    """
    slugs = [*domains[:1], *(item.domain for item in plan.work)]
    return tuple(
        dict.fromkeys(owner for slug in slugs for owner in registry.domains[slug].code_owners)
    )


def build_comment(plan: Plan, review: Review, stamp: Stamp, owners: Sequence[str]) -> str:
    """Build the comment that posts a plan.

    A blocked plan cannot be approved, so its comment shows no approval line: it asks for the
    missing data instead, which a later version of the plan takes in.

    Args:
        plan: A plan without problems.
        review: What the checks worked out for it.
        stamp: What it answers and was checked against.
        owners: Who should review it.
    """
    text = _render(plan, review, stamp)
    fingerprint = _fingerprint(text)
    if plan.blockers:
        opening = (
            f"{' '.join(owners)}: plan {stamp.version} is blocked, because data is missing, so it "
            "cannot be approved and nothing will be built. Please help find what is missing below. "
            "Once a domain document describes where it is, the request is planned again.\n\n"
        )
    else:
        opening = (
            f"{' '.join(owners)}: please review plan {stamp.version}. Nothing is to be built until "
            f"it is approved. To approve it, comment:\n\n```\n{approval(fingerprint)}\n```\n\n"
        )
    return f"{opening}{_MARKER}{fingerprint}{_MARKER_END}\n\n{text}"


def approval(fingerprint: str) -> str:
    """Return the comment that approves the plan with this fingerprint."""
    return f"{APPROVE} {fingerprint[:SHORT_FINGERPRINT]}"


def count_visible_words(plan: Plan, review: Review) -> int:
    """Count what a reviewer has to read, without the data at the end."""
    return len(_visible(plan, review, Stamp(1, 1, "", "")).split())


def is_plan(body: str) -> bool:
    """Say whether a comment claims to be a plan."""
    return _MARKER in body


def read_comment(body: str) -> tuple[Posted | None, str]:
    """Read a plan back from its comment.

    Returns:
        The plan, or None with the reason why it cannot be relied on.
    """
    _, found, rest = normalize(body).partition(_MARKER)
    fingerprint, ended, text = rest.partition(_MARKER_END)
    if not found or not ended:
        return None, "it is not a plan"
    changed = "it was changed after it was posted"
    text = normalize(text)
    if _fingerprint(text) != fingerprint:
        return None, changed
    data = text.partition(_DATA_START)[2].removesuffix(_DATA_END)
    try:
        values = YAML(typ="safe", pure=True).load(data)
        plan, problems = read_plan(values["plan"])
        stamp = Stamp(**values["posted"])
        review = _read_review(plan, values["worked_out"])
        if problems or _render(plan, review, stamp) != text:
            return None, changed
    except (YAMLError, KeyError, TypeError, AttributeError):
        return None, changed
    return Posted(stamp, plan, review, fingerprint), ""


def current_plan(comments: Sequence[Comment]) -> tuple[Posted | None, int, list[str]]:
    """Find the plan that counts among an issue's comments.

    Only people with a role on the repository can post one; anyone can comment.

    Returns:
        The latest plan that reads back exactly, with its comment, how many were posted, and a note
        for each one that does not read back.
    """
    readable, count, notes = posted_plans(comments)
    return (readable[-1] if readable else None), count, notes


def posted_plans(comments: Sequence[Comment]) -> tuple[list[Posted], int, list[str]]:
    """Read every plan among an issue's comments, oldest first.

    Returns:
        The plans that read back exactly, each with its comment, how many were posted, and a note
        for each one that does not read back.
    """
    readable, notes = [], []
    posted = [item for item in comments if item.association in TRUSTED and is_plan(item.body)]
    for item in posted:
        read, reason = read_comment(item.body)
        if read:
            readable.append(replace(read, comment=item))
        else:
            notes.append(f"{item.url or 'a plan'} is ignored: {reason}")
    return readable, len(posted), notes


def next_version(readable: Sequence[Posted], count: int) -> int:
    """Return the version number for the next plan of a request.

    It is one past the highest version that reads back, or past the number of plan comments if that
    is higher, so a deleted or broken comment never makes a number repeat one still on the issue.

    Args:
        readable: The plans that read back, as ``posted_plans`` returns them.
        count: How many plan comments there are, readable or not.
    """
    return max([count, *(each.stamp.version for each in readable)]) + 1


def overlap_problems(plan: Plan, others: Mapping[int, Plan]) -> list[str]:
    """Report work that another open request already plans, and work it no longer does.

    Args:
        plan: The plan to post.
        others: The current plan of each other open request, by issue number.
    """
    found = []
    for item in plan.work:
        for name in item.adds:
            found += [
                f"{item.id}: '{name}' is already planned in #{number}: list it under 'shared', or "
                "settle with its owner which request builds it"
                for number, other in others.items()
                if name in _added(other)
            ]
    for shared in plan.shared:
        if shared.issue not in others:
            found.append(f"shared: #{shared.issue} is not another open request with a plan")
        elif shared.name not in _added(others[shared.issue]):
            found.append(f"shared: the current plan of #{shared.issue} does not add {shared.name}")
    return found


def describe_planned(others: Mapping[int, Plan]) -> list[str]:
    """List what other open requests will add, with definitions, to compare meanings."""
    lines = []
    for number, plan in others.items():
        for item in plan.work:
            if item.adds:
                lines.append(f"#{number} {item.id}: {item.title}. Adds {', '.join(item.adds)}")
                lines += [f"  {each.term}: {each.means}" for each in item.definitions]
                lines += [f"  One row is: {item.row}"] if item.row else []
    return lines


def same_plan(first: Plan, second: Plan) -> bool:
    """Say whether two plans differ in nothing but the note about what changed."""
    one, other = to_data(first), to_data(second)
    return {**one, "changed": ""} == {**other, "changed": ""}


def _added(plan: Plan) -> set[str]:
    return {name for item in plan.work for name in item.adds}


def _fingerprint(text: str) -> str:
    return hashlib.sha256(normalize(text).encode()).hexdigest()


def _render(plan: Plan, review: Review, stamp: Stamp) -> str:
    data = {
        "posted": vars(stamp),
        "plan": to_data(plan),
        # Kept because the catalog they came from will have moved on.
        "worked_out": {
            "order": [item.id for item in review.order],
            **{
                key: {name: list(values) for name, values in getattr(review, key).items()}
                for key in ("blocked_by", "flags", "affects")
            },
        },
    }
    return f"{_visible(plan, review, stamp)}\n{_DATA_START}{dump(data)}{_DATA_END}"


def dump(data: Mapping) -> str:
    """Write plain data as YAML, in its own order."""
    yaml = YAML()
    yaml.default_flow_style = False
    yaml.width = 100
    yaml.indent(mapping=2, sequence=4, offset=2)
    output = io.StringIO()
    yaml.dump(data, output)
    return output.getvalue()


def _read_review(plan: Plan, data: Mapping) -> Review:
    items = {item.id: item for item in plan.work}
    return Review(
        order=tuple(items[name] for name in data["order"]),
        **{
            key: {name: tuple(values) for name, values in data[key].items()}
            for key in ("blocked_by", "flags", "affects")
        },
    )


def _visible(plan: Plan, review: Review, stamp: Stamp) -> str:
    """Write what the reviewer reads."""
    count = len(plan.work)
    if plan.blockers:
        outcome = "blocked, because data is missing"
    elif not count:
        outcome = "nothing needs building"
    else:
        outcome = "1 piece of work" if count == 1 else f"{count} pieces of work"
    lines = [f"## Plan {stamp.version}: {outcome}", "", plan.summary, ""]
    if plan.changed:
        lines += [f"**What changed:** {plan.changed}", ""]
    for blocker in plan.blockers:
        lines += [
            f"**Missing:** {blocker.missing} Looked in {_names(blocker.looked_in)}.",
            f"**To find out:** {blocker.ask}",
            "",
        ]
    lines += _section("Already there", [_reused_line(item) for item in plan.reused])
    lines += _section(
        "Expected from another request",
        [f"- `{item.name}`, from #{item.issue}" for item in plan.shared],
    )
    numbers = {item.id: number for number, item in enumerate(review.order, start=1)}
    work = [line for item in review.order for line in _work_lines(item, review, numbers)]
    lines += _section("To do, in this order", work)
    terms = [each for item in review.order for each in item.definitions]
    lines += _section(
        "Definitions",
        [f"- **{each.term}:** {each.means}" for each in dict.fromkeys(terms)],
    )
    lines += _section("Risks", [f"- {risk}" for risk in plan.risks])
    lines += _section("Questions", [_question_line(q, numbers) for q in plan.questions])
    return "\n".join(lines)


def _question_line(question: Question, numbers: Mapping[str, int]) -> str:
    """Write a question, with the numbers of the work that needs it when that is not all."""
    about = sorted(numbers[name] for name in question.about if name in numbers)
    if not about or len(about) == len(numbers):
        return f"- For the {question.to}: {question.ask}"
    return f"- For the {question.to}, about work {', '.join(map(str, about))}: {question.ask}"


def _section(title: str, lines: Sequence[str]) -> list[str]:
    return [f"**{title}**", "", *lines, ""] if lines else []


def _names(names: Sequence[str]) -> str:
    return ", ".join(f"`{name}`" for name in names)


def _reused_line(item: object) -> str:
    if item.fit == DIFFERS:
        return f"- `{item.name}` **may not fit, defined differently:** {item.note}"
    if item.fit == KNOWN_PROBLEM:
        return (
            f"- `{item.name}` **has a known problem:** {item.note} "
            f'`{item.document}` says: "{item.says}"'
        )
    return f"- `{item.name}`: {item.note}"


def _work_lines(item: WorkItem, review: Review, numbers: Mapping[str, int]) -> list[str]:
    number = numbers[item.id]
    flags = "".join(f" `{flag}`" for flag in review.flags[item.id])
    lines = [f"{number}. **{item.title}** ({item.task}, {item.domain}){flags}"]
    facts = [
        ("Adds", _names(item.adds)),
        ("Changes", _names(item.changes)),
        ("Also affects", _names(review.affects.get(item.id, ()))),
        ("Diagnoses", _names(item.diagnoses)),
        ("People enter data in", _names(item.records)),
        ("Reads", _names(item.reads)),
        ("Reads as it is today", _names(item.reads_current)),
        ("One row is", item.row.rstrip(".")),
        ("Keys", ", ".join(item.keys)),
        ("Joins", ", ".join(item.joins)),
        ("Data described in", _names((item.described_in,)) if item.described_in else ""),
        (
            "Blocked by",
            ", ".join(str(n) for n in sorted(numbers[b] for b in _blockers(item, review))),
        ),
    ]
    indent = " " * (len(str(number)) + 2)
    lines += [f"{indent}- {label}: {value}" for label, value in facts if value]
    return lines


def _blockers(item: WorkItem, review: Review) -> tuple[str, ...]:
    return review.blocked_by.get(item.id, ())
