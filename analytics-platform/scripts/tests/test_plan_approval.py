"""Tests for approving plans and turning them into sub-issues, with substitutes for gh and git."""

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import plans
import pytest
import request_issue
from brief_format import CORE, TYPES
from plan_approval import (
    CLOSE,
    CREATE,
    DONE,
    LINK,
    REPORT,
    UPDATE,
    SubIssue,
    judge,
    link_changes,
    read_approval,
    read_marker,
    render,
    shared_issues,
    steps,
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
    title, body = render(item, posted, posted.review)

    assert title == "Second report"
    assert body.startswith("Part of #12, plan 1: https://c/1\n")
    assert "- Reads: `work:reports/alpha/first`" in body
    assert "- For the requester: Do returns count?" in body
    request, name, fingerprint = read_marker(body)
    assert (request, name) == (12, "second")

    later = posted_from(plan_comment_for(version=2), "https://c/2")
    assert read_marker(render(item, later, later.review)[1])[2] == fingerprint
    renamed = replace(item, title="Another report")
    assert read_marker(render(renamed, posted, posted.review)[1])[2] != fingerprint
    assert read_marker("No marker here") is None


def existing(item: str, posted: Posted, **changes: object) -> SubIssue:
    """A sub-issue that matches the item as posted."""
    work = [each for each in posted.review.order if each.id == item]
    fingerprint = read_marker(render(work[0], posted, posted.review)[1])[2] if work else "0" * 64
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

    result = steps(posted, posted.review, found, {})

    assert [(step.item, step.action) for step in result] == [
        ("first", LINK),
        ("second", UPDATE),
        ("third", REPORT),
        ("gone", CLOSE),
        ("gone-busy", REPORT),
    ]
    assert result[1].blocked_by == ("first",)
    fresh = steps(posted, posted.review, [existing("first", posted, open=False)], {})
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


class FakeGitHub:
    """Stands in for ``gh``: holds issues, their links and labels, and records changes."""

    def __init__(self, *issues: dict, old: bool = False, fail_at: int = 0) -> None:
        """Start with some issues; ``fail_at`` fails that issue creation once."""
        self.issues = {issue["number"]: issue for issue in issues}
        self.changes: list[list[str]] = []
        self.old, self.fail_at, self.created = old, fail_at, 0
        self.pulls: dict[int, str] = {}

    def __call__(self, args: Sequence[str], body: str | None) -> str:
        """Answer one command."""
        words = list(args)
        if words[:2] == ["issue", "create"] and "--help" in words:
            return "--title string\n" + ("" if self.old else "--parent number\n")
        if words[:2] == ["issue", "view"]:
            return json.dumps(self._view(self.issues[int(words[2])]))
        if words[:2] == ["issue", "list"]:
            label = words[words.index("--label") + 1]
            listed = [item for item in self.issues.values() if label in self._labels(item)]
            return json.dumps(listed)
        if words[:2] == ["pr", "view"]:
            return json.dumps({"state": self.pulls[int(words[2])]})
        if words[0] == "api":
            return "head\n"
        if words[:2] == ["label", "create"]:
            return ""
        self.changes.append(words)
        if words[:2] == ["issue", "create"]:
            return self._create(words, body)
        number = int(words[2])
        issue = self.issues[number]
        if words[:2] == ["issue", "edit"]:
            self._edit(issue, words, body)
        elif words[:2] == ["issue", "close"]:
            issue["state"] = "CLOSED"
        return ""

    @staticmethod
    def _labels(item: dict) -> list[str]:
        return [label["name"] for label in item.get("labels", ())]

    @staticmethod
    def _view(item: dict) -> dict:
        blocked = {"nodes": [{"number": n} for n in item.get("blocked", ())]}
        parent = {"number": item["parent"]} if item.get("parent") else None
        pulls = [{"number": n} for n in item.get("pulls", ())]
        return item | {
            "blockedBy": blocked,
            "parent": parent,
            "closedByPullRequestsReferences": pulls,
        }

    def _create(self, words: list[str], body: str | None) -> str:
        self.created += 1
        if self.created == self.fail_at:
            self.fail_at = 0
            raise plans.subprocess.CalledProcessError(1, ["gh"], stderr="GitHub is down")
        number = max(self.issues) + 1
        blocked = (
            words[words.index("--blocked-by") + 1].split(",") if "--blocked-by" in words else []
        )
        self.issues[number] = {
            "number": number,
            "title": words[words.index("--title") + 1],
            "body": body,
            "state": "OPEN",
            "labels": [{"name": words[words.index("--label") + 1]}],
            "comments": [],
            "parent": int(words[words.index("--parent") + 1]),
            "blocked": [int(n) for n in blocked],
        }
        return f"https://github.com/o/r/issues/{number}\n"

    @staticmethod
    def _edit(issue: dict, words: list[str], body: str | None) -> None:
        if "--body-file" in words:
            issue["body"] = body
        if "--parent" in words:
            issue["parent"] = int(words[words.index("--parent") + 1])
        for flag, sign in (("--add-blocked-by", 1), ("--remove-blocked-by", -1)):
            if flag in words:
                numbers = {int(n) for n in words[words.index(flag) + 1].split(",")}
                have = set(issue.get("blocked", ()))
                issue["blocked"] = sorted(have | numbers if sign > 0 else have - numbers)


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
    """Run ``plans.py create`` in that repository."""

    def call(*args: str, gh: plans.Gh, status: str = "", listed: Sequence[str] = ()) -> int:
        def git(words: Sequence[str], folder: Path) -> str:
            if words[0] == "ls-files":
                return "\0".join(listed or files)
            return status if words[0] == "status" else "head\n"

        return plans.main(["--root", str(root), "create", *args], gh, git)

    return call


@pytest.fixture
def approved(plan_comment_for: Callable[..., str]) -> FakeGitHub:
    """GitHub with request 12, whose plan of three items is approved."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    return FakeGitHub(request_issue_data(said(body, number=1), said(named, number=2)))


def work_on(gh: FakeGitHub) -> dict[int, dict]:
    """The sub-issues that exist."""
    return {n: item for n, item in gh.issues.items() if "request-work" in gh._labels(item)}


def test_preview_changes_nothing(run, approved: FakeGitHub, capsys) -> None:
    """It lists what it would do, in order."""
    assert run("12", gh=approved) == 0

    out = capsys.readouterr().out
    assert "first: create a new sub-issue: First report" in out
    assert "third: create a new sub-issue: Third report, blocked by second" in out
    assert "Preview only: nothing was changed" in out
    assert approved.changes == []


def test_an_approved_plan_becomes_linked_sub_issues(run, approved: FakeGitHub, capsys) -> None:
    """Each waits for the one before, and a rerun changes nothing."""
    assert run("12", "--yes", gh=approved) == 0

    work = work_on(approved)
    assert [(n, item["title"], item["parent"], item["blocked"]) for n, item in work.items()] == [
        (13, "First report", 12, []),
        (14, "Second report", 12, [13]),
        (15, "Third report", 12, [14]),
    ]
    assert "`pay`" not in work[13]["body"] and "Do returns count?" in work[13]["body"]
    capsys.readouterr()

    assert run("12", "--yes", gh=approved) == 0
    assert "Nothing to change" in capsys.readouterr().out
    assert len(work_on(approved)) == 3


def test_a_stopped_run_is_completed_without_duplicates(run, approved: FakeGitHub, capsys) -> None:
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
    run, approved: FakeGitHub, plan_comment_for: Callable[..., str]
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
    run, approved: FakeGitHub, plan_comment_for: Callable[..., str], capsys
) -> None:
    """A changed item with an open pull request is reported, not edited."""
    assert run("12", "--yes", gh=approved) == 0
    approved.issues[14]["pulls"] = [99]
    approved.pulls[99] = "OPEN"
    revised = plan_comment_for(
        CHAIN.replace("Second report", "Second report, by month") + "changed: By month.\n", 2
    )
    named = approval(read_comment(revised)[0].fingerprint)
    approved.issues[12]["comments"] += [said(revised, number=3), said(named, number=4)]
    approved.changes.clear()
    capsys.readouterr()

    assert run("12", "--yes", gh=approved) == 0

    assert "For a person: #14 it changed in this version" in capsys.readouterr().out
    assert approved.changes == []


def test_an_unapproved_plan_creates_nothing(
    run, plan_comment_for: Callable[..., str], capsys
) -> None:
    """A stranger's approval is noted, not counted."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    gh = FakeGitHub(request_issue_data(said(body, number=1), said(named, "stranger", number=2)))

    assert run("12", "--yes", gh=gh) == 1

    captured = capsys.readouterr()
    assert "@stranger is not a code owner of alpha" in captured.out
    assert "Refused; nothing was created" in captured.err
    assert "'alpha' still needs an approval from alpha-owner" in captured.err
    assert gh.changes == []


def test_a_plan_the_catalog_has_overtaken_is_refused(
    run, approved: FakeGitHub, files: dict[str, str], capsys
) -> None:
    """The model it reads has gone since it was posted."""
    listed = [name for name in files if "fct_orders" not in name and not name.endswith("m.yml")]

    assert run("12", "--yes", gh=approved, listed=listed) == 1

    err = capsys.readouterr().err
    assert "no longer fits what exists" in err and "post a new version" in err
    assert approved.changes == []


def test_nothing_to_build_creates_nothing(
    run, plan_comment_for: Callable[..., str], capsys
) -> None:
    """The request is met as it is."""
    body = plan_comment_for(NOTHING)
    gh = FakeGitHub(
        request_issue_data(said(body, number=1), said(approval(read_comment(body)[0].fingerprint)))
    )

    assert run("12", "--yes", gh=gh) == 0
    assert "has nothing to build" in capsys.readouterr().out
    assert gh.changes == []


def test_a_blocked_plan_is_refused(run, plan_comment_for: Callable[..., str], capsys) -> None:
    """Approving it would approve nothing."""
    body = plan_comment_for(BLOCKED)
    gh = FakeGitHub(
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
    changes: dict, expected: str, run, approved: FakeGitHub, capsys
) -> None:
    """Nothing is created from a branch, or with a gh that cannot link sub-issues."""
    approved.old = changes.get("old", False)

    assert run("12", "--yes", gh=approved, status=changes.get("status", "")) == 1
    assert expected in capsys.readouterr().err
    assert approved.changes == []


def test_shared_work_needs_the_other_request_first(
    run, plan_comment_for: Callable[..., str], capsys
) -> None:
    """Request 12 relies on what request 7 delivers, and 7 is not approved."""
    other = plan_comment_for()
    shared = CHAIN.replace(
        "work:reports/alpha/first]\n    reads: [model", "work:reports/alpha/own]\n    reads: [model"
    ).replace("reads: [work:reports/alpha/first]", "reads: [work:reports/alpha/own]")
    body = plan_comment_for(shared + "shared:\n  - {name: work:reports/alpha/first, issue: 7}\n")
    gh = FakeGitHub(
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
    run, plan_comment_for: Callable[..., str], capsys
) -> None:
    """GitHub says whether a comment was edited; that is read, not guessed."""
    body = plan_comment_for()
    named = approval(read_comment(body)[0].fingerprint)
    gh = FakeGitHub(request_issue_data(said(body, number=1), said(named, edited=True, number=2)))

    assert run("12", "--yes", gh=gh) == 1
    assert "https://c/2 does not count: it was edited" in capsys.readouterr().out
    assert gh.changes == []
