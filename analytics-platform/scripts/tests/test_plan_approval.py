"""Tests for approving plans and turning them into sub-issues, with substitutes for gh and git."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import plans
import pytest
import request_issue
from brief_format import CORE, TYPES
from lifecycle import read_questions, read_work_for
from plan_approval import (
    CHANGED,
    CLOSE,
    CLOSED,
    CREATE,
    DONE,
    LINK,
    NOTHING_TO_BUILD,
    REFUSED,
    REPORT,
    UNCHANGED,
    UPDATE,
    SubIssue,
    closing_steps,
    describe_links,
    judge,
    link_changes,
    numbered,
    read_approval,
    read_marker,
    read_notes,
    render,
    reply,
    shared_issues,
    steps,
    trigger_line,
)
from plan_checks import Review, check_plan
from plan_comment import (
    Comment,
    Posted,
    Request,
    Stamp,
    approval,
    brief_fingerprint,
    build_comment,
    read_comment,
)
from plan_format import Blocker, Plan, Question, Shared, WorkItem, parse_plan
from registry import Registry, parse_registry

MODELS = """\
models:
  - name: fct_orders
    columns:
      - {name: order_id, description: Key.}
      - {name: wage, description: Pay., config: {meta: {sensitivity: [pay]}}}
"""
CHAIN = """\
summary: Three reports, each built on the one before.
reused:
  - {name: model:fct_orders, fit: fits, note: One row per order.}
work:
  - id: first
    title: First report
    task: reports
    domain: alpha
    adds: [work:reports/alpha/first]
    reads: [model:fct_orders.order_id]
  - id: second
    title: Second report
    task: reports
    domain: alpha
    adds: [work:reports/alpha/second]
    reads: [work:reports/alpha/first]
  - id: third
    title: Third report
    task: reports
    domain: alpha
    adds: [work:reports/alpha/third]
    reads: [work:reports/alpha/second]
questions:
  - {ask: Do returns count?, to: requester}
"""
TRACKS = {"reports": "ad_hoc", "apps": "persistent", "loads": "persistent"}
NOTHING = "summary: All there.\nreused:\n  - {name: model:fct_orders, fit: fits, note: Yes.}\n"
BLOCKED = (
    "summary: No data.\nblockers:\n  - missing: Training.\n    ask: Who holds it?\n"
    "    looked_in: [domains/alpha/README.md]\n"
)


def make_brief() -> str:
    """Write a valid brief that asks one question."""
    kind = TYPES[0]
    texts = {section.heading: "An answer." for section in (*CORE, *kind.sections())}
    texts |= {
        "Requester": "Name: Riley Sample",
        "Request types": f"- {kind.name}",
        "Business area": "- alpha",
        "Deadline": "No deadline",
    }
    return "# Orders\n\n" + "\n\n".join(f"## {head}\n{text}" for head, text in texts.items()) + "\n"


BODY = f"{request_issue.BRIEF_MARKER}\n\n{make_brief()}"


def said(body: str, login: str = "alpha-owner", edited: bool = False, number: int = 0) -> dict:
    """Describe a comment as GitHub does."""
    return {
        "authorAssociation": "OWNER",
        "author": {"login": login},
        "body": body,
        "url": f"https://c/{number}",
        "createdAt": f"2026-12-22T00:00:{number:02d}Z",
        "includesCreatedEdit": edited,
    }


@pytest.fixture
def files(make_files: Callable[..., dict[str, str]]) -> dict[str, str]:
    """The made-up repository, with one model."""
    return make_files(
        {"apps/screens/alpha/m.yml": MODELS, "apps/screens/alpha/fct_orders.sql": "select 1\n"}
    )


@pytest.fixture
def registry(files: dict[str, str]) -> Registry:
    """Its registry: alpha's code owner is @alpha-owner."""
    return parse_registry(files)[0]


@pytest.fixture
def plan_comment_for(files: dict[str, str], registry: Registry) -> Callable[..., str]:
    """Build the comment that posts a plan for issue 12."""

    def build(text: str = CHAIN, version: int = 1, body: str = BODY) -> str:
        plan, problems = parse_plan(text)
        assert problems == []
        catalog, _ = plans.catalogs.build_catalog(files, registry)
        review = check_plan(plan, catalog, registry)
        assert review.problems == ()
        stamp = Stamp(version, 12, brief_fingerprint(body), "head")
        return build_comment(plan, review, stamp, ["@alpha-owner"])

    return build


def posted_from(body: str, url: str = "https://c/1") -> Posted:
    """Read a plan comment back, as creation does."""
    posted, reason = read_comment(body)
    assert reason == ""
    return replace(posted, comment=Comment("OWNER", body, url, "alpha-owner"))


def test_an_approval_is_one_exact_line() -> None:
    """Only the first line counts, and it holds nothing else."""
    assert read_approval("/approve-plan 0123456789ab") == "0123456789ab"
    assert read_approval("  /approve-plan 0123456789ab  \r\nBecause it is fine.") == "0123456789ab"
    for body in (
        "/approve-plan 0123456789a",
        "/approve-plan 0123456789abc",
        "/approve-plan 0123456789AB",
        "/approve-plan 0123456789ab please",
        "Looks good\n/approve-plan 0123456789ab",
        "/approve-plan $(rm -rf .)",
        "approved",
    ):
        assert read_approval(body) is None, body


def test_the_plan_comment_gives_the_approval(plan_comment_for: Callable[..., str]) -> None:
    """It can be copied as it is, and the comment still reads back."""
    body = plan_comment_for()
    posted = posted_from(body)

    assert f"```\n{approval(posted.fingerprint)}\n```" in body
    assert read_approval(approval(posted.fingerprint)) == posted.fingerprint[:12]


def request_with(*comments: Comment, body: str = BODY) -> Request:
    """A request issue with some comments, oldest first."""
    return Request(12, "Orders", body, comments=comments)


def by_hand(*domains: str, blocked: bool = False) -> Posted:
    """A posted plan with work in some domains, written directly."""
    work = tuple(WorkItem(f"w{n}", "Work", "reports", slug) for n, slug in enumerate(domains))
    blockers = (Blocker("Training.", ("domains/alpha/README.md",), "Who?"),) if blocked else ()
    plan = Plan(summary="S.", work=work, blockers=blockers)
    comment = Comment("OWNER", "plan", "https://c/plan", "alpha-owner")
    return Posted(Stamp(2, 12, brief_fingerprint(BODY), "head"), plan, Review(), "f" * 64, comment)


def approve(login: str = "alpha-owner", named: str = "f" * 12, **changes: object) -> Comment:
    """An approval comment."""
    return replace(Comment("NONE", f"/approve-plan {named}", "https://c/ok", login), **changes)


def test_a_code_owner_approves_the_current_plan(registry: Registry) -> None:
    """The person who posted the plan may approve it while there is one maintainer."""
    posted = by_hand("alpha")

    assert (
        judge(request_with(posted.comment, approve()), posted, [], registry, "alpha").refusals == ()
    )


@pytest.mark.parametrize(
    ("comment", "reason"),
    [
        (approve(edited=True), "it was edited after it was posted"),
        (approve(named="e" * 12), "it approves plan 1, and plan 2 is current"),
        (approve(named="0" * 12), "it names no plan of this request"),
        (approve("stranger"), "@stranger is not a code owner of alpha"),
    ],
)
def test_approvals_that_do_not_count(comment: Comment, reason: str, registry: Registry) -> None:
    """Each says why, and the domain is still waiting."""
    posted = by_hand("alpha")
    older = replace(posted, stamp=replace(posted.stamp, version=1), fingerprint="e" * 64)

    verdict = judge(request_with(posted.comment, comment), posted, [older], registry, "alpha")

    assert verdict.refusals == ("'alpha' still needs an approval from alpha-owner",)
    assert reason in verdict.notes[0]


def test_an_approval_before_the_plan_does_not_count(registry: Registry) -> None:
    """It cannot have been about this version."""
    posted = by_hand("alpha")

    verdict = judge(request_with(approve(), posted.comment), posted, [], registry, "alpha")

    assert verdict.refusals == ("'alpha' still needs an approval from alpha-owner",)


def test_a_changed_brief_needs_a_new_plan(registry: Registry) -> None:
    """The plan answers the brief as it was."""
    posted = by_hand("alpha")
    changed = request_with(posted.comment, approve(), body=BODY + "\nMore.\n")

    assert "the brief changed" in judge(changed, posted, [], registry, "alpha").refusals[0]


def test_a_blocked_plan_cannot_be_approved(registry: Registry) -> None:
    """There is nothing to build until the data has a source."""
    posted = by_hand(blocked=True)

    verdict = judge(request_with(posted.comment, approve()), posted, [], registry, "alpha")

    assert "plan the request again once the data has a source" in verdict.refusals[0]


def test_every_domain_with_work_must_approve(registry: Registry) -> None:
    """One code owner cannot approve another domain's work."""
    posted = by_hand("alpha", "master")
    request = request_with(posted.comment, approve())

    assert judge(request, posted, [], registry, "alpha").refusals == (
        "'master' still needs an approval from master-owner",
    )
    request = request_with(posted.comment, approve(), approve("Master-Owner"))
    assert judge(request, posted, [], registry, "alpha").refusals == ()


def test_nothing_to_build_needs_the_main_domain(registry: Registry) -> None:
    """Someone must agree that the request is already met."""
    posted = by_hand()

    assert judge(request_with(posted.comment), posted, [], registry, "alpha").refusals == (
        "'alpha' still needs an approval from alpha-owner",
    )
    assert (
        judge(request_with(posted.comment, approve()), posted, [], registry, "alpha").refusals == ()
    )


def test_team_code_owners_cannot_approve(registry: Registry) -> None:
    """The workflow's token cannot read who is in a team."""
    teams = replace(registry.domains["alpha"], code_owners=("@org/analysts",))
    registry = replace(registry, domains={**registry.domains, "alpha": teams})
    posted = by_hand("alpha")

    verdict = judge(request_with(posted.comment, approve()), posted, [], registry, "alpha")

    assert verdict.refusals == (
        "'alpha' has only team code owners, whose approval cannot be confirmed",
    )


def test_a_sub_issue_says_what_to_build(plan_comment_for: Callable[..., str]) -> None:
    """Its marker ignores the version, but not the work."""
    posted = posted_from(plan_comment_for())
    item = posted.review.order[1]
    title, body = render(item, posted, posted.review, "ad_hoc")

    assert title == "Second report"
    assert body.startswith("Part of #12, plan 1: https://c/1\n")
    assert "- Reads: `work:reports/alpha/first`" in body
    assert "- For the requester: Do returns count?" in body
    request, name, fingerprint = read_marker(body)
    assert (request, name) == (12, "second")

    later = posted_from(plan_comment_for(version=2), "https://c/2")
    assert read_marker(render(item, later, later.review, "ad_hoc")[1])[2] == fingerprint
    renamed = replace(item, title="Another report")
    assert read_marker(render(renamed, posted, posted.review, "ad_hoc")[1])[2] != fingerprint
    assert read_marker("No marker here") is None


def test_a_sub_issue_says_its_track_and_how_to_link_to_it(
    plan_comment_for: Callable[..., str],
) -> None:
    """Neither the track nor its number changes the fingerprint; only the work does."""
    posted = posted_from(plan_comment_for())
    item = posted.review.order[1]
    _, body = render(item, posted, posted.review, "ad_hoc")
    _, persistent = render(item, posted, posted.review, "persistent", 14)

    assert "**Track:** ad hoc, so its stages are spec, build, check, review and verify." in body
    assert "spec, build, check, review, publish, verify and monitor." in persistent
    assert "```\nWork for #<number of this sub-issue>\n```" in body
    assert "```\nWork for #14\n```" in persistent
    assert (
        numbered(body, 14)
        .replace("ad hoc", "persistent")
        .replace("check, review and verify", "check, review, publish, verify and monitor")
        == persistent
    )
    assert "no closing keyword such as `Closes`" in body
    assert "in the pull request's spec section" in body
    assert read_questions(body) == ("For the requester: Do returns count?",)
    assert read_marker(persistent)[2] == read_marker(body)[2]

    quiet = posted_from(plan_comment_for(CHAIN.split("questions:")[0]))
    _, without = render(quiet.review.order[1], quiet, quiet.review, "ad_hoc")
    assert "spec section" not in without and read_questions(without) == ()


def test_a_question_about_some_work_goes_only_to_their_sub_issues(
    plan_comment_for: Callable[..., str],
) -> None:
    """A question that names its work is asked only where the answer is needed."""
    scoped = CHAIN.replace(
        "  - {ask: Do returns count?, to: requester}\n",
        "  - {ask: Do returns count?, to: requester, about: [second]}\n"
        "  - {ask: Who reads it?, to: code-owner}\n",
    )
    body = plan_comment_for(scoped)
    posted = posted_from(body)
    first, second, _ = (
        render(item, posted, posted.review, "ad_hoc")[1] for item in posted.review.order
    )

    assert read_questions(first) == ("For the code-owner: Who reads it?",)
    assert read_questions(second) == (
        "For the requester: Do returns count?",
        "For the code-owner: Who reads it?",
    )
    assert "- For the requester, about work 2: Do returns count?" in body
    assert "- For the code-owner: Who reads it?" in body
    assert posted.plan.questions[0].about == ("second",)


def test_a_sub_issue_without_its_own_questions_asks_for_no_spec_answers(
    plan_comment_for: Callable[..., str],
) -> None:
    """When every question is about other work, the sub-issue lists none."""
    scoped = CHAIN.replace("to: requester}", "to: requester, about: [third]}")
    posted = posted_from(plan_comment_for(scoped))
    _, first = render(posted.review.order[0], posted, posted.review, "ad_hoc")

    assert read_questions(first) == () and "spec section" not in first


def existing(item: str, posted: Posted, **changes: object) -> SubIssue:
    """A sub-issue that matches the item as posted."""
    work = [each for each in posted.review.order if each.id == item]
    fingerprint = (
        read_marker(render(work[0], posted, posted.review, "ad_hoc")[1])[2] if work else "0" * 64
    )
    return replace(SubIssue(1, 12, item, fingerprint, True, 12), **changes)


def test_each_sub_issue_gets_the_right_step(plan_comment_for: Callable[..., str]) -> None:
    """One row per line of the design's table."""
    posted = posted_from(plan_comment_for())
    found = [
        existing("first", posted),
        existing("second", posted, fingerprint="0" * 64),
        existing("third", posted, fingerprint="0" * 64, open_pull_request=True),
        existing("gone", posted, number=5),
        existing("gone-busy", posted, number=6, open_pull_request=True),
        existing("gone-done", posted, number=7, open=False),
        replace(existing("first", posted), request=99, item="other"),
    ]

    result = steps(posted, posted.review, found, {}, TRACKS)

    assert [(step.item, step.action) for step in result] == [
        ("first", LINK),
        ("second", UPDATE),
        ("third", REPORT),
        ("gone", CLOSE),
        ("gone-busy", REPORT),
    ]
    assert result[1].blocked_by == ("first",)
    fresh = steps(posted, posted.review, [existing("first", posted, open=False)], {}, TRACKS)
    assert [step.action for step in fresh] == [DONE, CREATE, CREATE]


def test_shared_work_waits_for_the_other_request() -> None:
    """Only items that read the shared name wait for it."""
    reads = WorkItem("uses", "Uses", "reports", "alpha", reads=("view:sales.revenue",))
    other = WorkItem("other", "Other", "reports", "alpha", reads=("model:x",))
    plan = Plan(work=(reads, other), shared=(Shared("view:sales.revenue", 7),))

    assert shared_issues(plan, {"view:sales.revenue": 40}) == ({"uses": (40,), "other": ()}, [])
    waits, missing = shared_issues(plan, {})
    assert missing == [
        "#7 must be approved and its sub-issues created first: it delivers view:sales.revenue"
    ]


def test_links_are_compared_with_what_the_plan_wants() -> None:
    """Missing parents and blockers are added; ones for dropped work are removed."""
    issue = SubIssue(3, 12, "third", "0" * 64, True, None, (1, 9))

    assert link_changes(issue, 12, [1, 2]) == (True, (2,), (9,))
    assert link_changes(replace(issue, parent=12), 12, [1, 9]) == (False, (), ())


def request_issue_data(*comments: dict, number: int = 12) -> dict:
    """Describe a request issue as GitHub does."""
    return {
        "number": number,
        "title": "Orders",
        "body": BODY,
        "state": "OPEN",
        "labels": [{"name": "request"}],
        "comments": list(comments),
    }


@pytest.fixture
def root(tmp_path: Path, files: dict[str, str]) -> Path:
    """The made-up repository on disk."""
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


@pytest.fixture
def run(root: Path, files: dict[str, str]) -> Callable[..., int]:
    """Run ``plans.py create``, or another command, in that repository."""

    def call(
        *args: str,
        gh: plans.Gh,
        status: str = "",
        listed: Sequence[str] = (),
        command: str = "create",
    ) -> int:
        def git(words: Sequence[str], folder: Path) -> str:
            if words[0] == "ls-files":
                return "\0".join(listed or files)
            return status if words[0] == "status" else "head\n"

        return plans.main(["--root", str(root), command, *args], gh, git)

    return call


@pytest.fixture
def approved(plan_comment_for: Callable[..., str], fake_github: type) -> Any:
    """GitHub with request 12, whose plan of three items is approved."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    return fake_github(request_issue_data(said(body, number=1), said(named, number=2)))


def work_on(gh: Any) -> dict[int, dict]:
    """The sub-issues that exist."""
    return {n: item for n, item in gh.issues.items() if "request-work" in gh.label_names(item)}


def test_preview_changes_nothing(run, approved: Any, capsys) -> None:
    """It lists what it would do, in order."""
    assert run("12", gh=approved) == 0

    out = capsys.readouterr().out
    assert "first: create a new sub-issue: First report" in out
    assert "third: create a new sub-issue: Third report, blocked by second" in out
    assert "Preview only: nothing was changed" in out
    assert approved.changes == []


def test_an_approved_plan_becomes_linked_sub_issues(run, approved: Any, capsys) -> None:
    """Each waits for the one before, and a rerun changes nothing."""
    assert run("12", "--yes", gh=approved) == 0

    work = work_on(approved)
    assert [(n, item["title"], item["parent"], item["blocked"]) for n, item in work.items()] == [
        (13, "First report", 12, []),
        (14, "Second report", 12, [13]),
        (15, "Third report", 12, [14]),
    ]
    assert "`pay`" not in work[13]["body"] and "Do returns count?" in work[13]["body"]
    assert [read_work_for(item["body"]) for item in work.values()] == [(13,), (14,), (15,)]
    assert "**Track:** ad hoc" in work[13]["body"]
    capsys.readouterr()

    assert run("12", "--yes", gh=approved) == 0
    assert "Nothing to change" in capsys.readouterr().out
    assert len(work_on(approved)) == 3


def test_a_stopped_run_is_completed_without_duplicates(run, approved: Any, capsys) -> None:
    """The first issue was created but GitHub failed before the second."""
    approved.fail_at = 2
    assert run("12", "--yes", gh=approved) == 1
    assert "GitHub is down" in capsys.readouterr().err
    approved.issues[13]["parent"] = None

    assert run("12", "--yes", gh=approved) == 0

    work = work_on(approved)
    assert [(n, item["parent"], item["blocked"]) for n, item in work.items()] == [
        (13, 12, []),
        (14, 12, [13]),
        (15, 12, [14]),
    ]


def test_a_revised_plan_closes_dropped_work(
    run, approved: Any, plan_comment_for: Callable[..., str]
) -> None:
    """Version 2 drops the third report; the others stay as they are."""
    assert run("12", "--yes", gh=approved) == 0
    start, end = CHAIN.index("  - id: third"), CHAIN.index("questions:")
    dropped = CHAIN[:start] + CHAIN[end:]
    revised = plan_comment_for(dropped + "changed: The third report is not needed.\n", version=2)
    named = approval(read_comment(revised)[0].fingerprint)
    approved.issues[12]["comments"] += [said(revised, number=3), said(named, number=4)]
    approved.changes.clear()

    assert run("12", "--yes", gh=approved) == 0

    assert approved.issues[15]["state"] == "CLOSED"
    assert [words[:3] for words in approved.changes] == [["issue", "close", "15"]]
    assert "Plan 2 no longer has this work." in approved.changes[0]


def test_work_under_way_is_left_for_a_person(
    run, approved: Any, plan_comment_for: Callable[..., str], capsys
) -> None:
    """A changed item with an open pull request is reported, not edited."""
    assert run("12", "--yes", gh=approved) == 0
    approved.add_pull(99, "Work for #14")
    revised = plan_comment_for(
        CHAIN.replace("Second report", "Second report, by month") + "changed: By month.\n", 2
    )
    named = approval(read_comment(revised)[0].fingerprint)
    approved.issues[12]["comments"] += [said(revised, number=3), said(named, number=4)]
    approved.changes.clear()
    capsys.readouterr()

    assert run("12", "--yes", gh=approved) == 0

    assert "For a person: #14 it changed in this version" in capsys.readouterr().out
    assert [words[:3] for words in approved.changes] == [["issue", "comment", "14"]]
    note = approved.issues[14]["comments"][-1]["body"]
    assert note.startswith("Plan 2 of #12 changes this work, but a pull request for it is open")
    assert approved.issues[14]["title"] == "Second report"
    approved.changes.clear()

    assert run("12", "--yes", gh=approved) == 0
    assert approved.changes == [], "the sub-issue is told once for each version"


@pytest.mark.parametrize(
    ("body", "state"),
    [("Closes #14", "OPEN"), ("Work for #14", "MERGED"), ("Work for #140", "OPEN")],
)
def test_only_an_open_work_for_line_counts_as_work_under_way(
    run, approved: Any, plan_comment_for: Callable[..., str], body: str, state: str
) -> None:
    """A closing keyword alone links nothing, and a merged pull request is no longer open."""
    assert run("12", "--yes", gh=approved) == 0
    approved.add_pull(99, body, state)
    revised = plan_comment_for(
        CHAIN.replace("Second report", "Second report, by month") + "changed: By month.\n", 2
    )
    named = approval(read_comment(revised)[0].fingerprint)
    approved.issues[12]["comments"] += [said(revised, number=3), said(named, number=4)]

    assert run("12", "--yes", gh=approved) == 0

    assert approved.issues[14]["title"] == "Second report, by month"


def test_an_unapproved_plan_creates_nothing(
    run, plan_comment_for: Callable[..., str], fake_github: type, capsys
) -> None:
    """A stranger's approval is noted, not counted."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    gh = fake_github(request_issue_data(said(body, number=1), said(named, "stranger", number=2)))

    assert run("12", "--yes", gh=gh) == 1

    captured = capsys.readouterr()
    assert "@stranger is not a code owner of alpha" in captured.out
    assert "Refused; nothing was created" in captured.err
    assert "'alpha' still needs an approval from alpha-owner" in captured.err
    assert gh.changes == []


def test_a_plan_the_catalog_has_overtaken_is_refused(
    run, approved: Any, files: dict[str, str], capsys
) -> None:
    """The model it reads has gone since it was posted."""
    listed = [name for name in files if "fct_orders" not in name and not name.endswith("m.yml")]

    assert run("12", "--yes", gh=approved, listed=listed) == 1

    err = capsys.readouterr().err
    assert "no longer fits what exists" in err and "post a new version" in err
    assert approved.changes == []


def test_nothing_to_build_creates_nothing(
    run, plan_comment_for: Callable[..., str], fake_github: type, capsys
) -> None:
    """The request is met as it is."""
    body = plan_comment_for(NOTHING)
    gh = fake_github(
        request_issue_data(said(body, number=1), said(approval(read_comment(body)[0].fingerprint)))
    )

    assert run("12", "--yes", gh=gh) == 0
    assert "has nothing to build" in capsys.readouterr().out
    assert gh.changes == []


def test_a_blocked_plan_is_refused(
    run, plan_comment_for: Callable[..., str], fake_github: type, capsys
) -> None:
    """Approving it would approve nothing."""
    body = plan_comment_for(BLOCKED)
    gh = fake_github(
        request_issue_data(said(body, number=1), said(approval(read_comment(body)[0].fingerprint)))
    )

    assert run("12", "--yes", gh=gh) == 1
    assert "once the data has a source" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"status": " M file\n"}, "uncommitted changes"),
        ({"old": True}, "this gh is too old to create sub-issues"),
    ],
)
def test_creation_needs_main_and_a_recent_gh(
    changes: dict, expected: str, run, approved: Any, capsys
) -> None:
    """Nothing is created from a branch, or with a gh that cannot link sub-issues."""
    approved.old = changes.get("old", False)

    assert run("12", "--yes", gh=approved, status=changes.get("status", "")) == 1
    assert expected in capsys.readouterr().err
    assert approved.changes == []


def test_shared_work_needs_the_other_request_first(
    run, plan_comment_for: Callable[..., str], fake_github: type, capsys
) -> None:
    """Request 12 relies on what request 7 delivers, and 7 is not approved."""
    other = plan_comment_for()
    shared = CHAIN.replace(
        "work:reports/alpha/first]\n    reads: [model", "work:reports/alpha/own]\n    reads: [model"
    ).replace("reads: [work:reports/alpha/first]", "reads: [work:reports/alpha/own]")
    body = plan_comment_for(shared + "shared:\n  - {name: work:reports/alpha/first, issue: 7}\n")
    gh = fake_github(
        request_issue_data(said(other, number=5), number=7),
        request_issue_data(said(body, number=1), said(approval(read_comment(body)[0].fingerprint))),
    )

    assert run("12", gh=gh) == 1
    assert "#7 must be approved and its sub-issues created first" in capsys.readouterr().err


def test_a_question_does_not_block_approval(registry: Registry) -> None:
    """Open questions travel with the sub-issues instead."""
    posted = by_hand("alpha")
    posted = replace(posted, plan=replace(posted.plan, questions=(Question("Who?", "requester"),)))

    assert (
        judge(request_with(posted.comment, approve()), posted, [], registry, "alpha").refusals == ()
    )


def test_a_plan_posted_before_approvals_still_reads_back(
    plan_comment_for: Callable[..., str],
) -> None:
    """Older comments have no approval line; only the fingerprinted text matters."""
    body = plan_comment_for()
    head, marker, rest = body.partition("<!-- request-plan: ")
    old = "@alpha-owner: please review plan 1. Nothing is to be built until it is approved.\n\n"

    assert read_comment(old + marker + rest)[0] == read_comment(body)[0]


def test_an_edited_approval_on_github_does_not_count(
    run, plan_comment_for: Callable[..., str], fake_github: type, capsys
) -> None:
    """GitHub says whether a comment was edited; that is read, not guessed."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    gh = fake_github(request_issue_data(said(body, number=1), said(named, edited=True, number=2)))

    assert run("12", "--yes", gh=gh) == 1
    assert "https://c/2 does not count: it was edited" in capsys.readouterr().out
    assert gh.changes == []


def test_a_vague_request_is_not_created(
    run, plan_comment_for: Callable[..., str], fake_github: type, capsys
) -> None:
    """Even approved, a request whose brief is too vague says how to clarify it first."""
    vague = BODY.replace("## Business area\n- alpha", "## Business area\nUnknown: not sure")
    body = plan_comment_for(body=vague)
    named = approval(read_comment(body)[0].fingerprint)
    data = request_issue_data(said(body, number=1), said(named, number=2)) | {"body": vague}
    gh = fake_github(data)

    assert run("12", "--yes", gh=gh) == 1

    err = capsys.readouterr().err
    assert "too vague to plan" in err and "briefs.py update 12 <file> --yes" in err
    assert gh.changes == []


@pytest.mark.parametrize("outcome", [CHANGED, UNCHANGED, NOTHING_TO_BUILD, REFUSED, CLOSED])
def test_a_reply_says_what_happened_and_is_read_as_nothing(outcome: str) -> None:
    """It mentions nobody, and no later run reads it as an approval or a plan."""
    lines = [
        "Request #12, plan 2:",
        "  first: create a new sub-issue: First report",
        "Note: https://c/2 does not count: @stranger is not a code owner of alpha",
        "<!-- request-plan: abc -->",
        "",
    ]

    text = reply(outcome, lines, "Led by @someone <!-- x -->")

    assert text.startswith("**")
    assert "\n\nLed by someone &lt;!-- x -->\n\n- Request #12, plan 2:\n" in text
    assert "- Request #12, plan 2:\n  - first: create a new sub-issue: First report\n" in text
    assert "@" not in text and "stranger is not a code owner" in text
    assert read_approval(text) is None
    assert read_comment(text)[0] is None and "<!--" not in text
    assert "\n- \n" not in text


def test_the_gaps_of_a_vague_brief_sit_under_their_reason() -> None:
    """The reason is given once, with one nested bullet per gap."""
    text = reply(REFUSED, ["issue #12 is too vague to plan. Not known:", "  Why: no", "  When: no"])

    expected = "- issue #12 is too vague to plan. Not known:\n  - Why: no\n  - When: no\n"
    assert text.endswith(expected)
    assert "\n\n\n" not in reply(REFUSED, ["One."], "")


@pytest.mark.parametrize("outcome", [CHANGED, UNCHANGED, NOTHING_TO_BUILD, REFUSED, CLOSED])
def test_each_outcome_has_its_own_heading(outcome: str) -> None:
    """A reader knows from the first line what happened; whether a comment counted is said apart."""
    heading = reply(outcome, []).partition("\n")[0]
    expected = {
        CHANGED: "done",
        UNCHANGED: "nothing changed",
        NOTHING_TO_BUILD: "close it once the requester agrees",
        REFUSED: "refused",
        CLOSED: "Reopening the request reopens none of them",
    }

    assert heading.startswith("**") and expected[outcome] in heading
    assert "counted" not in heading


def test_a_repair_says_which_links_changed() -> None:
    """Each kind of link is named only when it changed."""
    assert describe_links(12, (), ()) == "made it a sub-issue of #12"
    assert describe_links(None, (13, 14), ()) == "now blocked by #13, #14"
    assert describe_links(None, (), (9,)) == "no longer blocked by #9"
    assert describe_links(12, (13,), (9,)) == (
        "made it a sub-issue of #12; now blocked by #13; no longer blocked by #9"
    )


def trigger(number: int) -> str:
    """The URL GitHub gives the comment with this id."""
    return f"https://github.com/o/r/issues/12#issuecomment-{number}"


def test_judge_keeps_which_approvals_counted(registry: Registry) -> None:
    """The comment URLs, and why the others did not count."""
    posted = by_hand("alpha")
    older = replace(posted, stamp=replace(posted.stamp, version=1), fingerprint="e" * 64)
    comments = [
        approve(url=trigger(1)),
        approve(url=trigger(2), edited=True),
        approve(url=trigger(3), named="e" * 12),
    ]

    verdict = judge(request_with(posted.comment, *comments), posted, [older], registry, "alpha")

    assert verdict.counted == (trigger(1),)
    assert verdict.uncounted == (
        (trigger(2), "it was edited after it was posted"),
        (trigger(3), "it approves plan 1, and plan 2 is current"),
    )
    assert verdict.notes == tuple(f"{url} does not count: {why}" for url, why in verdict.uncounted)


@pytest.mark.parametrize(
    ("comments", "expected"),
    [
        ([approve(url=trigger(5))], "started this run]({url}) counted."),
        (
            [approve(url=trigger(5), named="0" * 12)],
            "]({url}) does not count: it names no plan of this request; plan 2 is current.",
        ),
        (
            [approve(url=trigger(4)), approve(url=trigger(5), named="0" * 12)],
            "plan 2 is current. Another comment approves plan 2, so the run went on.",
        ),
        (
            [approve(url=trigger(5), body="/approve-plan please")],
            "]({url}) is not an approval: its first line must hold `/approve-plan` and the 12",
        ),
        ([approve(url=trigger(4))], "no longer there, so it was not checked."),
    ],
)
def test_the_triggering_comment_is_said_first(
    comments: list[Comment], expected: str, registry: Registry
) -> None:
    """Counted, not counted (with or without another approval), not an approval, or gone."""
    posted = by_hand("alpha")
    request = request_with(posted.comment, *comments)
    verdict = judge(request, posted, [], registry, "alpha")

    line = trigger_line(request, posted, verdict, 5)

    assert expected.format(url=trigger(5)) in line
    assert "Another comment" not in line or verdict.refusals == ()


def test_a_trigger_before_the_plan_does_not_count(registry: Registry) -> None:
    """It was about an older version, which may since have been replaced."""
    posted = by_hand("alpha")
    request = request_with(approve(url=trigger(5)), posted.comment, approve(url=trigger(6)))
    verdict = judge(request, posted, [], registry, "alpha")

    assert trigger_line(request, posted, verdict, 5).endswith(
        "does not count: it was posted before plan 2."
    )


def test_a_trigger_is_not_judged_when_the_plan_is_not(registry: Registry) -> None:
    """A blocked plan is refused before any approval is read, so there is nothing to say."""
    posted = by_hand(blocked=True)
    request = request_with(posted.comment, approve(url=trigger(5)))

    assert trigger_line(request, posted, judge(request, posted, [], registry, "alpha"), 5) == ""


def test_work_under_way_is_told_once_per_version(plan_comment_for: Callable[..., str]) -> None:
    """A changed and a dropped item with an open pull request; then both already told."""
    posted = posted_from(plan_comment_for())
    busy = {"fingerprint": "0" * 64, "open_pull_request": True}
    found = [existing("third", posted, **busy), existing("gone", posted, number=5, **busy)]

    changed, dropped = (
        step for step in steps(posted, posted.review, found, {}, TRACKS) if step.note
    )

    assert changed.note.startswith("Plan 1 of #12 changes this work")
    assert dropped.note.startswith("Plan 1 of #12 drops this work")
    notes = read_notes([changed.note, "Thanks!"])
    assert notes == ("<!-- request-work-note: 12/plan-1 -->",)
    told = [replace(each, notes=notes) for each in found]
    assert [step.note for step in steps(posted, posted.review, told, {}, TRACKS)] == [
        "",
        "",
        "",
        "",
    ]


def closed_request(state: str = "CLOSED", labels: Sequence[str] = ("request",)) -> Request:
    """Request 12, closed unless said otherwise."""
    return Request(12, "Orders", BODY, state, tuple(labels))


def test_closing_a_request_closes_its_open_sub_issues() -> None:
    """Closed ones are left out; one with open work is told once."""
    found = [
        SubIssue(15, 12, "c", "0" * 64, True),
        SubIssue(13, 12, "a", "0" * 64, True),
        SubIssue(14, 12, "b", "0" * 64, False),
        SubIssue(16, 12, "d", "0" * 64, True, open_pull_request=True),
        SubIssue(17, 99, "e", "0" * 64, True),
    ]

    refusals, todo = closing_steps(closed_request(), found)

    assert refusals == []
    assert [(step.issue.number, step.action) for step in todo] == [
        (13, CLOSE),
        (15, CLOSE),
        (16, REPORT),
    ]
    assert todo[0].note == "Request #12 was closed, so this work is no longer planned."
    assert "a pull request for this work is open" in todo[2].note
    told = replace(found[3], notes=read_notes([todo[2].note]))
    assert closing_steps(closed_request(), [told]) == ([], [])


@pytest.mark.parametrize(
    ("issue", "reason"),
    [
        (closed_request(state="OPEN"), "issue #12 is open"),
        (closed_request(labels=()), "has no 'request' label"),
    ],
)
def test_closing_needs_a_closed_request(issue: Request, reason: str) -> None:
    """Nothing is closed for an open issue, or one that is not a request."""
    refusals, todo = closing_steps(issue, [SubIssue(13, 12, "a", "0" * 64, True)])

    assert reason in refusals[0] and todo == []


def replies(gh: Any, number: int = 12) -> list[str]:
    """The comments on an issue that are replies from a run."""
    bodies = [each["body"] for each in gh.issues[number]["comments"]]
    return [body for body in bodies if body.startswith("**Plan approval") or "**Request" in body]


def test_without_reply_nothing_is_said_on_the_request(run, approved: Any) -> None:
    """A maintainer running it by hand posts no comment unless asked."""
    assert run("12", "--yes", gh=approved) == 0

    assert replies(approved) == []


def test_a_preview_never_replies(run, approved: Any) -> None:
    """Even when asked to."""
    assert run("12", "--reply", gh=approved) == 0

    assert approved.changes == []


def test_a_reply_lists_the_sub_issues(run, approved: Any) -> None:
    """Then a rerun says that nothing changed."""
    assert run("12", "--yes", "--reply", gh=approved) == 0

    (done,) = replies(approved)
    assert done.startswith("**Plan approval: done.**")
    assert "- Request #12, plan 1:" in done and "- Created https://github.com/o/r/issues/15" in done

    assert run("12", "--yes", "--reply", gh=approved) == 0
    assert replies(approved)[-1].startswith("**Plan approval: nothing changed.**")


def test_a_refusal_is_replied_to_and_still_fails(
    run, plan_comment_for: Callable[..., str], fake_github: type, capsys
) -> None:
    """With the reasons, and the approvals that did not count."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    gh = fake_github(request_issue_data(said(body, number=1), said(named, "stranger", number=2)))

    assert run("12", "--yes", "--reply", gh=gh) == 1

    (refused,) = replies(gh)
    assert refused.startswith("**Plan approval: refused.**")
    assert "https://c/2 does not count: stranger is not a code owner of alpha" in refused
    assert "- Plan 1: 'alpha' still needs an approval from alpha-owner" in refused
    assert work_on(gh) == {}
    assert "Refused; nothing was created" in capsys.readouterr().err


def test_a_reply_first_says_whether_its_comment_counted(
    run, plan_comment_for: Callable[..., str], fake_github: type, capsys
) -> None:
    """A comment naming no plan, after one that counted; other notes stay in the log."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    counted = said(named, number=2) | {"url": trigger(2)}
    stray = said("/approve-plan 000000000000", number=3) | {"url": trigger(3)}
    gh = fake_github(request_issue_data(said(body, number=1), counted, stray))

    assert run("12", "--yes", "--reply", "--trigger", "3", gh=gh) == 0

    (done,) = replies(gh)
    heading, _, lead = done.split("\n")[:3]
    assert heading == "**Plan approval: done.** The sub-issues now follow the approved plan."
    assert lead == (
        f"[The comment that started this run]({trigger(3)}) does not count: it names no plan of "
        "this request; plan 1 is current. Another comment approves plan 1, so the run went on."
    )
    assert "Note:" not in done
    assert f"Note: {trigger(3)} does not count" in capsys.readouterr().out

    assert run("12", "--yes", "--reply", "--trigger", "2", gh=gh) == 0
    again = replies(gh)[-1]
    assert again.split("\n")[2] == f"[The comment that started this run]({trigger(2)}) counted."


def test_without_a_trigger_every_note_is_replied(
    run, plan_comment_for: Callable[..., str], fake_github: type
) -> None:
    """Run by hand, nothing is known about which comment matters."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    stray = said("/approve-plan 000000000000", number=3)
    gh = fake_github(request_issue_data(said(body, number=1), said(named, number=2), stray))

    assert run("12", "--yes", "--reply", gh=gh) == 0

    (done,) = replies(gh)
    assert "- Note: https://c/3 does not count" in done and "started this run" not in done


def test_a_rerun_keeps_sub_issues_and_says_what_it_repaired(run, approved: Any, capsys) -> None:
    """Nothing is said to be repaired unless it was, and then which link."""
    assert run("12", "--yes", gh=approved) == 0
    capsys.readouterr()

    assert run("12", "--yes", gh=approved) == 0
    out = capsys.readouterr().out
    assert "first: keep #13\n" in out and "second: keep #14, blocked by first" in out
    assert "repair" not in out.lower()

    approved.issues[14]["blocked"] = []
    approved.issues[15]["parent"] = None
    assert run("12", "--yes", gh=approved) == 0
    out = capsys.readouterr().out
    assert "Repaired the links of #14: now blocked by #13" in out
    assert "Repaired the links of #15: made it a sub-issue of #12" in out


def test_a_closed_sub_issue_is_left_as_it_is(run, approved: Any, capsys) -> None:
    """It says so once."""
    assert run("12", "--yes", gh=approved) == 0
    approved.issues[15]["state"] = "CLOSED"
    capsys.readouterr()

    assert run("12", "--yes", gh=approved) == 0
    assert "third: leave #15 as it is: it is closed\n" in capsys.readouterr().out


def test_a_vague_request_replies_with_its_gaps_nested(
    run, plan_comment_for: Callable[..., str], fake_github: type
) -> None:
    """One reason, the gaps under it, and no line starting with the issue number."""
    vague = BODY.replace("## Business area\n- alpha", "## Business area\nUnknown: not sure")
    body = plan_comment_for(body=vague)
    named = approval(read_comment(body)[0].fingerprint)
    data = request_issue_data(said(body, number=1), said(named, number=2)) | {"body": vague}
    gh = fake_github(data)

    assert run("12", "--yes", "--reply", gh=gh) == 1

    (refused,) = replies(gh)
    items = [line for line in refused.split("\n") if line.lstrip().startswith("- ")]
    assert items[0].startswith("- issue #12 is too vague to plan.")
    assert items[1:] and all(line.startswith("  - ") for line in items[1:])
    assert not any(line.lstrip("- ").startswith("#12") for line in items)


def test_a_refusal_that_cannot_be_replied_to_still_says_why(run, fake_github: type, capsys) -> None:
    """An approval on an issue that is not there."""
    gh = fake_github()

    assert run("12", "--yes", "--reply", gh=gh) == 1

    captured = capsys.readouterr()
    assert "no issue #12" in captured.err or "no issue #12" in captured.out


def test_nothing_to_build_is_replied_to(
    run, plan_comment_for: Callable[..., str], fake_github: type
) -> None:
    """The request is met as it is, and the reply says to close it."""
    body = plan_comment_for(NOTHING)
    named = approval(read_comment(body)[0].fingerprint)
    gh = fake_github(request_issue_data(said(body, number=1), said(named, number=2)))

    assert run("12", "--yes", "--reply", gh=gh) == 0

    (met,) = replies(gh)
    assert met.startswith("**Plan approval: nothing to build.**")


@pytest.fixture
def created(run, approved: Any) -> Any:
    """Request 12 with its three sub-issues, 13 to 15, then closed by a person."""
    assert run("12", "--yes", gh=approved) == 0
    approved(["issue", "close", "12", "--reason", "not planned"], None)
    approved.changes.clear()
    return approved


def test_closing_previews_then_closes(run, created: Any, capsys) -> None:
    """Each open sub-issue is closed as not planned; the request is told, once."""
    created.issues[15]["state"] = "CLOSED"
    capsys.readouterr()

    assert run_close(run, "12", gh=created) == 0
    assert "#13 first: close as not planned" in capsys.readouterr().out
    assert created.changes == []

    assert run_close(run, "12", "--yes", "--reply", gh=created) == 0

    assert [(n, item["state"]) for n, item in work_on(created).items()] == [
        (13, "CLOSED"),
        (14, "CLOSED"),
        (15, "CLOSED"),
    ]
    assert created.issues[13]["stateReason"] == "NOT_PLANNED"
    assert created.issues[13]["comments"][-1]["body"].startswith("Request #12 was closed")
    assert created.issues[15].get("stateReason") is None
    (told,) = replies(created)
    assert told.startswith("**Request closed.**")
    assert "- Closed #13 as not planned\n- Closed #14 as not planned\n" in told
    created.changes.clear()

    assert run_close(run, "12", "--yes", "--reply", gh=created) == 0
    assert created.changes == []


def test_closing_leaves_work_under_way(run, created: Any) -> None:
    """A sub-issue with an open pull request stays open and is told."""
    created.add_pull(99, "Work for #14")

    assert run_close(run, "12", "--yes", gh=created) == 0

    assert created.issues[14]["state"] == "OPEN"
    assert "a pull request for this work is open" in created.issues[14]["comments"][-1]["body"]
    created.changes.clear()
    assert run_close(run, "12", "--yes", gh=created) == 0
    assert created.changes == []


def test_closing_an_open_request_is_refused(run, approved: Any, capsys) -> None:
    """Nothing is closed, and the reason is given."""
    assert run_close(run, "12", "--yes", gh=approved) == 1

    assert "issue #12 is open" in capsys.readouterr().err
    assert approved.changes == []


def run_close(run: Callable[..., int], *args: str, gh: Any) -> int:
    """Run ``plans.py close`` through the same fixture as ``create``."""
    return run(*args, gh=gh, command="close")
