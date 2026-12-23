"""End-to-end tests of how people steer a request in GitHub, from its issue to its sub-issues.

Each test drives the real ``briefs.py`` and ``plans.py`` commands against one simulated GitHub, so
what one command leaves behind is what the next one reads. Comments by people are added as GitHub
web would add them. Plans are fixed files, written as a planner would after reading the comments:
these tests confirm the scripts, not the planner's judgment.
"""

import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import briefs
import plan_comment
import plans
import pytest
from plan_checks import check_plan
from plan_comment import APPROVE, Stamp, approval, brief_fingerprint, build_comment, read_comment
from plan_format import parse_plan
from registry import parse_registry

MODELS = """\
models:
  - name: fct_orders
    columns:
      - {name: order_id, description: Key.}
"""
BRIEF = """\
# Orders by office

## Requester
Name: Riley Sample

## Request types
- Get a list

## Business area
- alpha

## Decision or action it supports
Which offices to call first.

## Why it matters
Calls take a week each.

## If it is wrong
The wrong offices are called.

## What is needed
Every order, by office.

## Included and excluded
Everything.

## Time period
2026

## Expected or trusted figure
No figure to compare with.

## Deadline
No deadline

## Get a list: who or what is on it
One line per order.

## Get a list: details
Office and month.

## Get a list: use
Calls to offices.
"""
REUSED = "reused:\n  - {name: model:fct_orders, fit: fits, note: One row per order.}\n"
FIRST = """\
  - id: first
    title: First report
    task: reports
    domain: alpha
    adds: [work:reports/alpha/first]
    reads: [model:fct_orders.order_id]
"""
SECOND = """\
  - id: second
    title: Second report
    task: reports
    domain: alpha
    adds: [work:reports/alpha/second]
    reads: [work:reports/alpha/first]
"""
THIRD = """\
  - id: third
    title: Third report
    task: reports
    domain: alpha
    adds: [work:reports/alpha/third]
    reads: [work:reports/alpha/second]
"""
QUESTION = "questions:\n  - {ask: Do returns count?, to: requester}\n"
CHAIN = (
    f"summary: Three reports, each built on the one before.\n{REUSED}work:\n{FIRST}{SECOND}{THIRD}"
)
ASKS = CHAIN + QUESTION
OWNER = "alpha-owner"


def unknown(*headings: str) -> str:
    """Return the brief with some sections recorded as unknown."""
    text = BRIEF
    for heading in headings:
        pattern = rf"(## {re.escape(heading)}\n).*?(?=\n## |\Z)"
        text, count = re.subn(pattern, r"\1Unknown: not sure\n", text, flags=re.DOTALL)
        assert count == 1
    return text


VAGUE = unknown("What is needed")


class Journey:
    """One made-up repository and one simulated GitHub, with a step for each thing people do."""

    def __init__(self, root: Path, files: dict[str, str], gh: Any) -> None:
        """Work in ``root``, which holds ``files``, against ``gh``."""
        self.root, self.files, self.gh = root, files, gh
        self.saved = 0

    def git(self, words: Sequence[str], folder: Path) -> str:
        """A clean checkout at the head of the default branch."""
        if words[0] == "ls-files":
            return "\0".join(self.files)
        return "" if words[0] == "status" else "head\n"

    def save(self, folder: str, text: str) -> str:
        """Write a new file under the repository, and return its path."""
        self.saved += 1
        path = self.root / folder / f"{self.saved}.{'yml' if folder == 'data/plans' else 'md'}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def briefs(self, *words: str) -> int:
        """Run ``briefs.py``."""
        return briefs.main(["--root", str(self.root), *words], self.gh)

    def plans(self, *words: str) -> int:
        """Run ``plans.py``."""
        return plans.main(["--root", str(self.root), *words], self.gh, self.git)

    def request(self, text: str) -> int:
        """Create the issue for a brief, as the interview does, and return its number."""
        assert self.briefs("issue", self.save("data/requests", text), "--yes") == 0
        return max(self.gh.issues)

    def clarify(self, number: int, edit: Callable[[str], str]) -> int:
        """Fetch the brief of an issue, edit it, and put it back."""
        path = str(self.root / "data/requests" / f"fetched-{number}-{self.saved}.md")
        self.saved += 1
        assert self.briefs("fetch", str(number), path) == 0
        text = Path(path).read_text(encoding="utf-8")
        Path(path).write_text(edit(text), encoding="utf-8")
        return self.briefs("update", str(number), path, "--yes")

    def publish(self, number: int, plan: str) -> int:
        """Post a version of the plan, as the planner does once the maintainer agrees."""
        return self.plans("publish", str(number), self.save("data/plans", plan), "--yes")

    def approve(self, number: int, version: int | None = None, who: str = OWNER) -> None:
        """Comment the approval line of a version, the current one unless named."""
        posted = {
            each.stamp.version: each
            for each in (read_comment(c["body"])[0] for c in self.gh.issues[number]["comments"])
            if each
        }
        chosen = posted[version or max(posted)]
        self.gh.say(number, approval(chosen.fingerprint), who, "OWNER")

    def create(self, number: int) -> int:
        """Run what the approval workflow runs, for the newest comment that would start it.

        A later comment that is not an approval starts no run, and a rerun replays the same
        comment, so the newest one that starts with the command is the trigger.
        """
        urls = [
            each["url"]
            for each in self.gh.issues[number]["comments"]
            if each["body"].startswith(APPROVE)
        ]
        trigger = ["--trigger", urls[-1].rsplit("-", 1)[1]] if urls else []
        return self.plans("create", str(number), "--yes", "--reply", *trigger)

    def close(self, number: int) -> int:
        """Close a request in GitHub web, then run what the closing workflow runs."""
        self.gh(["issue", "close", str(number), "--reason", "not planned"], None)
        return self.plans("close", str(number), "--yes", "--reply")

    def replies(self, number: int) -> list[str]:
        """The replies from the workflows on an issue, oldest first."""
        bodies = [each["body"] for each in self.gh.issues[number]["comments"]]
        return [body for body in bodies if body.startswith(("**Plan approval", "**Request"))]

    def open_pull_request(self, issue: dict) -> None:
        """Someone opens a pull request for a sub-issue."""
        number = 900 + issue["number"]
        self.gh.issues[issue["number"]]["pulls"] = [number]
        self.gh.pulls[number] = "OPEN"

    def work(self, number: int) -> list[dict]:
        """The sub-issues of a request, in the order they were created."""
        return list(self.gh.sub_issues(number).values())

    def labels(self, number: int) -> list[str]:
        """The labels of an issue."""
        return self.gh.label_names(self.gh.issues[number])


@pytest.fixture
def files(make_files: Callable[..., dict[str, str]]) -> dict[str, str]:
    """The made-up repository, with one model; alpha's code owner is @alpha-owner."""
    return make_files(
        {"apps/screens/alpha/m.yml": MODELS, "apps/screens/alpha/fct_orders.sql": "select 1\n"}
    )


@pytest.fixture
def journey(tmp_path: Path, files: dict[str, str], fake_github: type) -> Journey:
    """The repository on disk, and GitHub without issues."""
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    return Journey(tmp_path, files, fake_github())


def settle(text: str) -> str:
    """Write in what the requester settled."""
    return text.replace("## What is needed\nUnknown: not sure", "## What is needed\nEvery order.")


def test_a_plannable_request_reaches_sub_issues(journey: Journey) -> None:
    """The path every other journey joins: issue, plan, approval, sub-issues."""
    number = journey.request(BRIEF)

    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    assert journey.create(number) == 0

    work = journey.work(number)
    assert [item["title"] for item in work] == ["First report", "Second report", "Third report"]
    assert [item["blocked"] for item in work] == [[], [work[0]["number"]], [work[1]["number"]]]


# (a) A clarified request reaches sub-issues


def test_a_clarified_request_reaches_sub_issues(journey: Journey) -> None:
    """Refused while vague; planned, approved and created once its brief is settled."""
    number = journey.request(VAGUE)
    assert journey.labels(number) == ["request", "needs-clarification"]
    assert journey.publish(number, CHAIN) == 1

    assert journey.clarify(number, settle) == 0

    assert journey.labels(number) == ["request"]
    assert "Needs clarification" not in journey.gh.issues[number]["body"]
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    assert len(journey.work(number)) == 3


def test_a_request_clarified_in_two_rounds(journey: Journey, capsys) -> None:
    """The first update leaves it vague, and only the second makes it plannable."""
    number = journey.request(unknown("What is needed", "Deadline"))

    def deadline_only(text: str) -> str:
        return text.replace("## Deadline\nUnknown: not sure", "## Deadline\nNo deadline")

    assert journey.clarify(number, deadline_only) == 0
    assert journey.labels(number) == ["request", "needs-clarification"]
    capsys.readouterr()
    assert journey.plans("show", str(number)) == 1
    assert "What is needed: not sure" in capsys.readouterr().err

    assert journey.clarify(number, settle) == 0
    assert journey.labels(number) == ["request"]
    assert journey.plans("show", str(number)) == 0


def test_updating_a_planned_brief_needs_a_new_version(journey: Journey, capsys) -> None:
    """The preview says so, and the plan for the old brief can no longer be approved."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    capsys.readouterr()

    assert journey.clarify(number, lambda text: text.replace("Office and month.", "Office.")) == 0

    assert "Plan 1 on the issue answers the old brief" in capsys.readouterr().out
    assert journey.create(number) == 1
    assert "the brief changed after the plan was posted" in capsys.readouterr().err
    assert journey.work(number) == []


# (b) A vague request never leads to sub-issues


def test_an_approval_on_a_vague_request_creates_nothing(journey: Journey, capsys) -> None:
    """There is no plan, and the refusal says to clarify the request first."""
    number = journey.request(VAGUE)
    journey.gh.say(number, "/approve-plan 0123456789ab", OWNER, "OWNER")
    capsys.readouterr()

    assert journey.create(number) == 1

    assert "too vague to plan" in capsys.readouterr().err
    assert journey.work(number) == []
    (refused,) = journey.replies(number)
    items = [line for line in refused.split("\n") if line.lstrip().startswith("- ")]
    assert items[0].startswith(f"- issue #{number} is too vague to plan.")
    assert len(items) > 1 and all(line.startswith("  - ") for line in items[1:])


def test_a_plan_forged_on_a_vague_request_is_not_read(
    journey: Journey, files: dict[str, str]
) -> None:
    """A stranger posts a comment shaped like a plan, and a code owner approves it."""
    number = journey.request(VAGUE)
    registry = parse_registry(files)[0]
    plan, _ = parse_plan(CHAIN)
    review = check_plan(plan, plans.catalogs.build_catalog(files, registry)[0], registry)
    stamp = Stamp(1, number, brief_fingerprint(journey.gh.issues[number]["body"]), "head")
    forged = build_comment(plan, review, stamp, ["@alpha-owner"])
    journey.gh.say(number, forged, "stranger", "NONE")
    journey.gh.say(number, approval(read_comment(forged)[0].fingerprint), OWNER, "OWNER")

    assert journey.create(number) == 1

    words = ["issue", "view", str(number), "--json", plan_comment.REQUEST_FIELDS]
    request = plan_comment.read_request(json.loads(journey.gh(words, None)))
    assert plan_comment.current_plan(request.comments)[0] is None
    assert journey.work(number) == []


def test_removing_the_label_by_hand_settles_nothing(journey: Journey, capsys) -> None:
    """The brief still says what is unknown."""
    number = journey.request(VAGUE)
    journey.gh.unlabel(number, "needs-clarification")
    journey.gh.say(number, "/approve-plan 0123456789ab", OWNER, "OWNER")
    capsys.readouterr()

    assert journey.plans("show", str(number)) == 1
    assert "too vague to plan" in capsys.readouterr().err
    assert journey.publish(number, CHAIN) == 1
    assert journey.create(number) == 1
    assert journey.work(number) == []


def test_answers_only_in_comments_settle_nothing(journey: Journey, capsys) -> None:
    """Planning reads the brief, not the comments."""
    number = journey.request(VAGUE)
    journey.gh.say(number, "What is needed: every order, by office.")
    capsys.readouterr()

    assert journey.plans("show", str(number)) == 1
    assert "What is needed: not sure" in capsys.readouterr().err
    assert journey.labels(number) == ["request", "needs-clarification"]
    assert journey.create(number) == 1
    assert journey.work(number) == []


# (c) A requested change reaches sub-issues through a new version

BY_MONTH = CHAIN.replace("title: Second report", "title: Second report, by month")
BY_MONTH += "changed: The second report is split by month, as the code owner asked.\n"


def test_a_change_asked_before_approval(journey: Journey) -> None:
    """The sub-issues match the version that answers it."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.gh.say(number, "Please split the second report by month.", OWNER, "OWNER")

    assert journey.publish(number, BY_MONTH) == 0
    journey.approve(number)
    assert journey.create(number) == 0

    titles = [item["title"] for item in journey.work(number)]
    assert titles == ["First report", "Second report, by month", "Third report"]
    assert all("plan 2" in item["body"] for item in journey.work(number))


def test_approving_the_version_that_was_changed(journey: Journey, capsys) -> None:
    """Version 1 is no longer what would be built."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    assert journey.publish(number, BY_MONTH) == 0
    journey.approve(number, version=1)
    capsys.readouterr()

    assert journey.create(number) == 1

    captured = capsys.readouterr()
    assert "it approves plan 1, and plan 2 is current" in captured.out
    assert "'alpha' still needs an approval" in captured.err
    assert journey.work(number) == []


def test_a_change_asked_after_sub_issues_exist(journey: Journey) -> None:
    """A new item is created, the changed one updated, the rest left as they are."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    first, second, third = journey.work(number)
    untouched = (dict(first), dict(third))
    journey.gh.say(number, "Please add a fourth report, and split the second by month.")
    fourth = THIRD.replace("third", "fourth").replace("Third", "Fourth")
    fourth = fourth.replace("alpha/second", "alpha/third")
    revised = BY_MONTH.replace("changed:", f"{fourth}changed:").replace(
        "split by month, as", "split by month, and a fourth report added, as"
    )
    journey.gh.changes.clear()

    assert journey.publish(number, revised) == 0
    journey.approve(number)
    assert journey.create(number) == 0

    work = journey.work(number)
    assert [item["title"] for item in work] == [
        "First report",
        "Second report, by month",
        "Third report",
        "Fourth report",
    ]
    assert work[3]["blocked"] == [third["number"]]
    assert work[1]["comments"][-1]["body"] == "Updated for plan 2."
    assert (journey.gh.issues[first["number"]], journey.gh.issues[third["number"]]) == untouched


def test_a_change_comment_alone_changes_nothing(journey: Journey, capsys) -> None:
    """Without a new version, a rerun of creation finds nothing to do."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    journey.gh.say(number, "Please split the second report by month.", OWNER, "OWNER")
    journey.gh.changes.clear()
    capsys.readouterr()

    assert journey.create(number) == 0

    assert "Nothing to change" in capsys.readouterr().out
    assert [words[:3] for words in journey.gh.changes] == [["issue", "comment", str(number)]]
    assert journey.replies(number)[-1].startswith("**Plan approval: nothing changed.**")


# (d) Answers reach sub-issues through a new version

ANSWERED = (
    CHAIN.replace(
        "reads: [model:fct_orders.order_id]\n",
        "reads: [model:fct_orders.order_id]\n"
        "    definitions:\n      - term: Orders\n"
        "        means: Every order placed, returns included.\n",
    )
    + "changed: Returns count, as the requester answered.\n"
)


def test_an_answer_before_approval(journey: Journey) -> None:
    """The sub-issues carry what the answer settled, and no longer ask."""
    number = journey.request(BRIEF)
    assert journey.publish(number, ASKS) == 0
    journey.gh.say(number, "Yes, returns count.")

    assert journey.publish(number, ANSWERED) == 0
    journey.approve(number)
    assert journey.create(number) == 0

    work = journey.work(number)
    assert "**Orders:** Every order placed, returns included." in work[0]["body"]
    assert not any("Do returns count?" in item["body"] for item in work)


def test_approved_with_the_question_open(journey: Journey) -> None:
    """Every sub-issue asks it, to settle before its pull request."""
    number = journey.request(BRIEF)
    assert journey.publish(number, ASKS) == 0
    journey.approve(number)

    assert journey.create(number) == 0

    work = journey.work(number)
    assert len(work) == 3
    assert all("- For the requester: Do returns count?" in item["body"] for item in work)


def test_an_answer_after_sub_issues_exist(journey: Journey, capsys) -> None:
    """A comment alone changes nothing; the version that settles it updates every open one."""
    number = journey.request(BRIEF)
    assert journey.publish(number, ASKS) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    first, second, third = journey.work(number)
    journey.gh.issues[third["number"]]["state"] = "CLOSED"
    done = dict(journey.gh.issues[third["number"]])
    journey.gh.say(number, "Yes, returns count.")
    bodies = [item["body"] for item in journey.work(number)]

    assert journey.create(number) == 0
    assert [item["body"] for item in journey.work(number)] == bodies

    assert journey.publish(number, ANSWERED) == 0
    journey.approve(number)
    assert journey.create(number) == 0

    first, second, third = journey.work(number)
    assert "Do returns count?" not in first["body"] and "Do returns count?" not in second["body"]
    assert "returns included" in first["body"]
    assert journey.gh.issues[third["number"]] == done


# Replies on the request


def test_every_run_answers_on_the_request(journey: Journey) -> None:
    """Created, then a rerun that changes nothing: one reply each."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)

    assert journey.create(number) == 0
    assert journey.create(number) == 0

    done, unchanged = journey.replies(number)
    assert done.startswith("**Plan approval: done.**")
    urls = [f"https://github.com/o/r/issues/{item['number']}" for item in journey.work(number)]
    assert all(f"- Created {url}\n" in done for url in urls)
    assert unchanged.startswith("**Plan approval: nothing changed.**")
    assert all(reply.split("\n")[2].endswith(") counted.") for reply in (done, unchanged))
    first = journey.work(number)[0]["number"]
    assert f"  - first: keep #{first}\n" in unchanged and "repair" not in unchanged.lower()


def test_a_comment_that_does_not_count_says_so_first(journey: Journey, capsys) -> None:
    """Plan 1 is approved; a later comment names no plan, and its run says that, not 'counted'."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    stray = journey.gh.say(number, f"{APPROVE} 000000000000", OWNER, "OWNER")
    capsys.readouterr()

    assert journey.create(number) == 0

    reply = journey.replies(number)[-1]
    heading, _, lead = reply.split("\n")[:3]
    assert heading.startswith("**Plan approval: nothing changed.**")
    assert lead.startswith(f"[The comment that started this run]({stray}) does not count:")
    assert lead.endswith("Another comment approves plan 1, so the run went on.")
    assert "counted" not in heading and "Note:" not in reply
    assert f"Note: {stray} does not count" in capsys.readouterr().out


def test_a_refused_approval_is_answered_on_the_request(journey: Journey) -> None:
    """Approving the version that was changed; the reason is on the issue, not only in the run."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    assert journey.publish(number, BY_MONTH) == 0
    journey.approve(number, version=1)

    assert journey.create(number) == 1

    (refused,) = journey.replies(number)
    assert refused.startswith("**Plan approval: refused.**")
    assert "it approves plan 1, and plan 2 is current" in refused
    assert "@" not in refused
    assert journey.work(number) == []


def test_a_domain_still_waiting_is_answered_and_a_later_approval_counts(
    journey: Journey,
) -> None:
    """Work in two domains; the replies do not get in the way of the second approval."""
    number = journey.request(BRIEF)
    master = THIRD.replace("domain: alpha", "domain: master").replace("alpha/third", "master/third")
    assert journey.publish(number, CHAIN.replace(THIRD, master)) == 0
    journey.approve(number)

    assert journey.create(number) == 1
    (waiting,) = journey.replies(number)
    assert "'master' still needs an approval from master-owner" in waiting

    journey.approve(number, who="master-owner")
    assert journey.create(number) == 0
    assert journey.replies(number)[-1].startswith("**Plan approval: done.**")
    assert len(journey.work(number)) == 3


def test_nothing_to_build_is_answered_on_the_request(journey: Journey) -> None:
    """The reply says to close the request once the requester agrees."""
    number = journey.request(BRIEF)
    assert journey.publish(number, f"summary: It is all there.\n{REUSED}") == 0
    journey.approve(number)

    assert journey.create(number) == 0

    (met,) = journey.replies(number)
    assert "close it once the requester agrees" in met
    assert journey.work(number) == []


def test_work_under_way_is_told_when_the_plan_changes(journey: Journey) -> None:
    """Version 2 changes an item whose pull request is open: it is told once, and left."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    second = journey.work(number)[1]
    journey.open_pull_request(second)

    assert journey.publish(number, BY_MONTH) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    assert journey.create(number) == 0

    issue = journey.gh.issues[second["number"]]
    notes = [each["body"] for each in issue["comments"] if "pull request" in each["body"]]
    assert len(notes) == 1 and notes[0].startswith(f"Plan 2 of #{number} changes this work")
    assert issue["title"] == "Second report"
    assert f"#{second['number']}" in journey.replies(number)[-2]


# Closing a request


def test_closing_a_request_closes_its_open_work(journey: Journey) -> None:
    """One done, one under way, one open: only the open one is closed; a rerun does nothing."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    first, second, third = journey.work(number)
    journey.gh(["issue", "close", str(first["number"])], None)
    journey.open_pull_request(second)
    done = dict(journey.gh.issues[first["number"]])

    assert journey.close(number) == 0

    issues = journey.gh.issues
    assert issues[first["number"]] == done
    assert issues[second["number"]]["state"] == "OPEN"
    assert (
        "a pull request for this work is open" in issues[second["number"]]["comments"][-1]["body"]
    )
    assert (issues[third["number"]]["state"], issues[third["number"]]["stateReason"]) == (
        "CLOSED",
        "NOT_PLANNED",
    )
    told = journey.replies(number)[-1]
    assert told.startswith("**Request closed.**") and f"#{third['number']}" in told
    journey.gh.changes.clear()

    assert journey.plans("close", str(number), "--yes", "--reply") == 0
    assert journey.gh.changes == []


def test_an_approval_on_a_closed_request_creates_nothing(journey: Journey) -> None:
    """Closed before anyone approved: the approval is refused, and said so."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    assert journey.close(number) == 0
    journey.approve(number)

    assert journey.create(number) == 1

    assert "is closed" in journey.replies(number)[-1]
    assert journey.work(number) == []


def test_updating_a_brief_names_the_sub_issues_it_leaves(journey: Journey, capsys) -> None:
    """They keep describing the old brief until a new plan is approved."""
    number = journey.request(BRIEF)
    assert journey.publish(number, CHAIN) == 0
    journey.approve(number)
    assert journey.create(number) == 0
    bodies = [item["body"] for item in journey.work(number)]
    capsys.readouterr()

    assert journey.clarify(number, lambda text: text.replace("Office and month.", "Office.")) == 0

    names = ", ".join(f"#{item['number']}" for item in journey.work(number))
    assert f"Open sub-issues {names} still describe the old brief" in capsys.readouterr().out
    assert [item["body"] for item in journey.work(number)] == bodies
