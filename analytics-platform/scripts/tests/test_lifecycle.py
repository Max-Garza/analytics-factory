"""Tests for the stages of a sub-issue and the work check, without GitHub."""

import dataclasses
import inspect
from dataclasses import replace
from pathlib import Path

import lifecycle
import pytest
from analytics_core import find_repo_root
from lifecycle import (
    AD_HOC,
    BLOCKED,
    CURRENT,
    PASSED,
    PERSISTENT,
    WAITING,
    WORKFLOW_FILE,
    Check,
    Progress,
    Pull,
    Run,
    Work,
)

SHA = "a" * 40
QUESTION = "For the requester: Do returns count?"
OTHER = "For the code owner: Which table holds returns?"
GREEN = (Check("check", "SUCCESS", "t1"), Check("work", "SUCCESS", "t1"))
ALL_STEPS = {"publish": "success", "verify": "success", "monitor": "success"}


def merged(number: int = 101, sha: str = SHA, at: str = "2026-12-22T10:00:00Z") -> Pull:
    """A pull request for #14 that was merged."""
    return Pull(number, "Work for #14", "MERGED", merge_commit=sha, merged=at)


def run(sha: str = SHA, steps: dict | None = None, **changes: object) -> Run:
    """An after-merge run that counts, unless changed."""
    found = Run(7, WORKFLOW_FILE, "push", "main", sha, True, ALL_STEPS if steps is None else steps)
    return replace(found, url="https://r/7", finished="2026-12-22T11:00:00Z", **changes)


def work(track: str = PERSISTENT, **changes: object) -> Work:
    """Sub-issue 14 of request 12, task ``apps``, with no pull request yet."""
    return replace(Work(14, track, 12, "apps", "Second report"), **changes)


def shown(progress: Progress) -> dict[str, str]:
    """Each stage with how it is shown."""
    return dict(progress.stages)


# Reading a pull request's body (1.1)


def test_each_track_has_its_stages() -> None:
    """Ad hoc work has no publish or monitor."""
    assert lifecycle.stages(PERSISTENT) == (
        "spec",
        "build",
        "check",
        "review",
        "publish",
        "verify",
        "monitor",
    )
    assert lifecycle.stages(AD_HOC) == ("spec", "build", "check", "review", "verify")
    with pytest.raises(ValueError, match="track 'weekly'"):
        lifecycle.stages("weekly")


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Work for #14\n\n## Why\n", (14,)),
        ("work for #14  \r\nWork for #15", (14, 15)),
        ("## What changed\nNothing.\n", ()),
        ("", ()),
        ("See Work for #14 later.", ()),
        ("<!-- Work for #14 -->\n", ()),
    ],
)
def test_work_for_lines_hold_nothing_else(body: str, expected: tuple[int, ...]) -> None:
    """One line, two lines, none; a mention inside a sentence or a hidden comment is no link."""
    assert lifecycle.read_work_for(body) == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Work for #14\nCloses #14", (14,)),
        ("Work for #14\nfixes: #15 and resolved o/r#16", (15, 16)),
        ("Resolves https://github.com/o/r/issues/14", (14,)),
        ("Work for #14\nCloses #140", (140,)),
        ("Work for #14\nIt discloses #14.", ()),
    ],
)
def test_closing_keywords_are_found(body: str, expected: tuple[int, ...]) -> None:
    """For the named issue or another one, in each form GitHub accepts."""
    assert lifecycle.closing_references(body) == expected


SPEC_BODY = f"""\
Work for #14

## What changed

- {QUESTION} Not here: this section is not the spec.

## Spec

- {QUESTION}
  No, returns are left out.
- {OTHER} The returns table.

## How it was verified
"""


def test_the_spec_section_ends_at_the_next_heading() -> None:
    """Only the text under the heading counts."""
    section = lifecycle.spec_section(SPEC_BODY)

    assert section.startswith(f"- {QUESTION}\n  No, returns")
    assert "verified" not in section
    assert lifecycle.spec_section("## Why\nBecause.\n") == ""


def test_questions_are_read_from_the_sub_issue() -> None:
    """They are the list under the heading the plan approval writes."""
    body = f"**apps**, domain **alpha**\n\n{lifecycle.QUESTIONS_HEADING}\n\n- {QUESTION}\n\nMore."

    assert lifecycle.read_questions(body) == (QUESTION,)
    assert lifecycle.read_task(body) == "apps"
    assert lifecycle.read_questions("**apps**, domain **alpha**\n") == ()
    assert lifecycle.read_task("") == ""


@pytest.mark.parametrize(
    ("spec", "problem"),
    [
        (f"- {QUESTION}\n  No.\n- {OTHER} Returns.", ""),
        (f"- {QUESTION.upper()}: no.\n- {OTHER}\n  Returns.", ""),
        (f"- {QUESTION}\n  No.", f"does not repeat the question: {OTHER}"),
        (f"- {QUESTION}\n- {OTHER} Returns.", f"does not answer the question: {QUESTION}"),
        (f"- {QUESTION}\nNo.\n- {OTHER} Returns.", f"does not answer the question: {QUESTION}"),
        ("- Do returns count?\n  No.\n- which table holds returns? Returns.", ""),
        (
            "- Do returns count?\n- Which table holds returns? Returns.",
            f"does not answer the question: {QUESTION}",
        ),
        (
            "- Returns count?\n  No.\n- Which table holds returns? Returns.",
            f"does not repeat the question: {QUESTION}",
        ),
        (
            f"- {QUESTION}\n  Not answered yet.\n- {OTHER} Returns.",
            f"does not answer the question: {QUESTION}",
        ),
        (f"- {QUESTION} TBD\n- {OTHER} Returns.", f"does not answer the question: {QUESTION}"),
        (
            f"- {QUESTION}\n  No.\n- {OTHER}\n  Waiting for an answer.",
            f"does not answer the question: {OTHER}",
        ),
        (f"- {QUESTION}\n  Not yet, but yes.\n- {OTHER} Open to all.", ""),
    ],
)
def test_each_question_needs_an_answer(spec: str, problem: str) -> None:
    """On its line or on the indented lines below it; a line that is not indented is no answer.

    The item may leave out who the question is for. Saying there is no answer yet is no answer.
    """
    problems = lifecycle.spec_problems(f"## Spec\n\n{spec}\n", [QUESTION, OTHER])

    assert problems == ([f"the spec section {problem}"] if problem else [])


def test_the_answers_are_read_for_each_question() -> None:
    """None for a question left out, an empty string for one with no answer."""
    spec = f"## Spec\n\n- {QUESTION}\n  No, they do not.\n"
    spec += "- Which table holds returns? Not answered yet.\n"

    answers = lifecycle.spec_answers(spec, [QUESTION, OTHER, "Who signs it off?"])

    assert answers == [(QUESTION, "No, they do not."), (OTHER, ""), ("Who signs it off?", None)]


def test_without_questions_no_spec_section_is_needed() -> None:
    """The body may leave the section out."""
    assert lifecycle.spec_problems("Work for #14\n", []) == []


# The work check (1.2)


def decide(body: str, **changes: object) -> lifecycle.Decision:
    """Decide the check for pull request 102, naming open sub-issue 14 unless changed."""
    facts = {
        "named": work(questions=(QUESTION,)),
        "named_open": True,
        "others": (),
        "blockers": (),
    } | changes
    return lifecycle.decide(Pull(102, body), **facts)


ANSWERED = f"Work for #14\n\n## Spec\n\n- {QUESTION} No.\n"


def test_a_pull_request_with_its_questions_answered_passes() -> None:
    """It says what it found."""
    decision = decide(ANSWERED)

    assert (decision.work, decision.refusals) == (14, ())
    assert decision.passed == (
        "it serves #14",
        "no other open pull request serves it",
        "every open question is answered",
    )


def test_a_body_without_a_work_for_line_is_not_request_work() -> None:
    """It passes, whatever else it says."""
    decision = decide("Closes #14\n", named=None, named_open=False)

    assert (decision.work, decision.refusals) == (None, ())


def done(number: int, request: int = 12) -> Progress:
    """A blocker whose every stage passed."""
    return lifecycle.progress(
        work(number=number, request=request, pulls=(merged(),), runs=(run(),))
    )


def at_verify(number: int, request: int = 12) -> Progress:
    """A blocker whose verification failed."""
    failed = run(steps={"publish": "success", "verify": "failure", "monitor": "skipped"})
    return lifecycle.progress(
        work(number=number, request=request, pulls=(merged(),), runs=(failed,))
    )


@pytest.mark.parametrize(
    ("body", "changes", "refusal"),
    [
        (
            "Work for #14\nWork for #15",
            {},
            "it names #14, #15: a pull request serves one sub-issue",
        ),
        ("Work for #14", {"named": None}, "#14 is not a sub-issue of a request: name an open"),
        ("Work for #14", {"named_open": False}, "#14 is closed: name an open sub-issue"),
        (ANSWERED + "Closes #14\n", {}, "it closes #14 on merge: link it with the line"),
        (ANSWERED, {"others": (99,)}, "#14 already has an open pull request: #99"),
        ("Work for #14", {}, f"the spec section does not repeat the question: {QUESTION}"),
        (
            f"Work for #14\n## Spec\n- {QUESTION}\n",
            {},
            f"the spec section does not answer the question: {QUESTION}",
        ),
        (
            ANSWERED,
            {"blockers": (at_verify(13),)},
            "waiting for #13, at verify, blocked: it must be done first",
        ),
        (
            ANSWERED,
            {"blockers": (done(13), at_verify(40, request=30))},
            "waiting for #40 of request #30, at verify, blocked: it must be done first",
        ),
    ],
)
def test_each_refusal(body: str, changes: dict, refusal: str) -> None:
    """The check fails and says why."""
    decision = decide(body, **changes)

    assert any(each.startswith(refusal) for each in decision.refusals), decision.refusals


def test_a_closing_keyword_for_another_issue_is_allowed() -> None:
    """Only closing its own sub-issue on merge skips verification."""
    assert decide(ANSWERED + "Closes #50\n").refusals == ()


def test_answering_the_last_question_passes() -> None:
    """Editing the body is enough: the check reads the body as it is."""
    named = work(questions=(QUESTION, OTHER))
    one = decide(ANSWERED, named=named)
    both = decide(ANSWERED + f"- {OTHER} Returns.\n", named=named)

    assert one.refusals == (f"the spec section does not repeat the question: {OTHER}",)
    assert both.refusals == ()


def test_done_blockers_pass() -> None:
    """Merged is not enough; done is."""
    assert decide(ANSWERED, blockers=(done(13),)).passed[-1] == "every blocker is done"


# Stages from evidence (1.3)


def test_without_a_pull_request_the_stage_is_spec() -> None:
    """And it says which line to use."""
    progress = lifecycle.progress(work())

    assert progress.current == "spec" and not progress.done
    assert shown(progress)["spec"] == CURRENT and shown(progress)["monitor"] == WAITING
    assert "'Work for #14'" in progress.needs


@pytest.mark.parametrize("track", [PERSISTENT, AD_HOC])
@pytest.mark.parametrize(
    ("pull", "stage"),
    [
        (Pull(102, "Work for #14", draft=True), "spec"),
        (Pull(102, ANSWERED, draft=True), "build"),
        (Pull(102, ANSWERED, checks=(Check("check", "SUCCESS"), Check("work"))), "check"),
        (Pull(102, ANSWERED, checks=(Check("check", "FAILURE"), GREEN[1])), "check"),
        (Pull(102, ANSWERED, checks=GREEN), "review"),
    ],
)
def test_each_stage_before_the_merge(track: str, pull: Pull, stage: str) -> None:
    """Questions, then draft, then every required check, then the review and merge."""
    progress = lifecycle.progress(work(track, questions=(QUESTION,), pulls=(pull,)))

    assert progress.current == stage
    assert shown(progress)[stage] == CURRENT
    assert progress.pull == 102


def test_failed_checks_are_named() -> None:
    """And one that has not finished."""
    pull = Pull(102, ANSWERED, checks=(Check("check", "FAILURE"),))

    assert lifecycle.progress(work(pulls=(pull,))).needs == "failed: check; not finished: work"


@pytest.mark.parametrize(
    ("track", "steps", "stage"),
    [
        (PERSISTENT, None, "publish"),
        (PERSISTENT, {"publish": "success"}, "verify"),
        (PERSISTENT, {"publish": "success", "verify": "success"}, "monitor"),
        (AD_HOC, None, "verify"),
    ],
)
def test_each_stage_after_the_merge(track: str, steps: dict | None, stage: str) -> None:
    """Until its run has a result, the stage is the first step without one."""
    runs = () if steps is None else (run(steps=steps, completed=False),)
    progress = lifecycle.progress(work(track, pulls=(merged(),), runs=runs))

    assert progress.current == stage and shown(progress)[stage] == CURRENT
    assert shown(progress)["review"] == PASSED


@pytest.mark.parametrize("track", [PERSISTENT, AD_HOC])
def test_a_passed_run_makes_it_done(track: str) -> None:
    """Every stage of its track passed; an ad hoc run has no publish or monitor."""
    steps = {"verify": "success"} if track == AD_HOC else ALL_STEPS
    progress = lifecycle.progress(work(track, pulls=(merged(),), runs=(run(steps=steps),)))

    assert progress.done and progress.current == ""
    assert progress.finished == "2026-12-22T11:00:00Z"


@pytest.mark.parametrize(
    "change",
    [
        {"path": ".github/workflows/check.yml"},
        {"path": ".github/workflows/work-merged.yml@refs/heads/fake"} | {"branch": "fake"},
        {"branch": "fake"},
        {"event": "workflow_dispatch"},
        {"head_sha": "b" * 40},
    ],
)
def test_only_the_after_merge_run_for_the_merge_counts(change: dict) -> None:
    """Another workflow file, another branch, another event or another commit is no evidence."""
    progress = lifecycle.progress(work(pulls=(merged(),), runs=(run(**change),)))

    assert not progress.done and progress.current == "publish"
    assert progress.run is None


def test_a_failed_step_is_blocked() -> None:
    """The stages after it wait, and it says how to fix it."""
    progress = at_verify(14)

    assert progress.current == "verify"
    assert (shown(progress)["publish"], shown(progress)["verify"]) == (PASSED, BLOCKED)
    assert shown(progress)["monitor"] == WAITING
    assert progress.needs.startswith("verify ended in failure in https://r/7: fix it")


def test_a_fix_after_a_failure_starts_again_and_then_passes() -> None:
    """A second pull request is shown until it is merged; its own run then decides."""
    failed = run(steps={"publish": "failure"})
    fix = Pull(102, "Work for #14", "OPEN", checks=GREEN)
    progress = lifecycle.progress(work(pulls=(merged(), fix), runs=(failed,)))
    assert (progress.current, progress.pull) == ("review", 102)

    later = merged(102, "c" * 40, "2026-12-23T10:00:00Z")
    progress = lifecycle.progress(work(pulls=(merged(), later), runs=(run("c" * 40),)))
    assert progress.done and progress.pull == 102


def test_closed_by_hand_is_not_done() -> None:
    """The sub-issue's state is not evidence: the facts do not even hold it."""
    assert "open" not in Work.__dataclass_fields__
    assert not lifecycle.progress(work(pulls=(merged(),))).done


def test_a_closed_pull_request_counts_for_nothing() -> None:
    """One closed without a merge leaves the stage at spec."""
    closed = Pull(101, "Work for #14", "CLOSED")

    assert lifecycle.progress(work(pulls=(closed,))).current == "spec"


def test_a_blocker_that_is_not_done_holds_the_check() -> None:
    """The check stage waits, and names the blocker and its stage."""
    pull = Pull(102, "Work for #14", checks=GREEN)
    progress = lifecycle.progress(work(pulls=(pull,)), [at_verify(13)])

    assert progress.current == "check" and shown(progress)["check"] == WAITING
    assert progress.waiting_for == ("#13, at verify, blocked",)
    assert progress.needs == "waiting for #13, at verify, blocked"


def test_a_check_that_ran_before_the_blocker_was_done_is_named() -> None:
    """Pushing or editing runs it again."""
    early = Pull(102, "Work for #14", checks=(Check("work", "FAILURE", "2026-12-22T10:30:00Z"),))
    late = replace(early, checks=(Check("work", "FAILURE", "2026-12-22T11:30:00Z"),))

    assert "push to the pull request or edit" in lifecycle.stale_check(early, [done(13)])
    assert lifecycle.stale_check(late, [done(13)]) == ""
    assert lifecycle.stale_check(early, [at_verify(13)]) == ""
    assert lifecycle.stale_check(early, []) == ""


def test_the_lines_printed_for_a_stage() -> None:
    """Its track, each stage, what is next and what it waits for."""
    pull = Pull(102, "Work for #14", checks=GREEN)
    lines = lifecycle.describe(lifecycle.progress(work(AD_HOC, pulls=(pull,)), [at_verify(13)]))

    assert lines[0] == "#14, ad hoc track, pull request #102"
    assert lines[1:6] == [
        "  spec: passed",
        "  build: passed",
        "  check: waiting",
        "  review: waiting",
        "  verify: waiting",
    ]
    assert lines[6:] == [
        "Next, check needs: waiting for #13, at verify, blocked",
        "Waiting for #13, at verify, blocked",
    ]
    assert lifecycle.describe(done(14))[-1] == "Done: every stage passed."


# Comments (1.4)


def test_the_result_names_stages_without_a_task_check() -> None:
    """Each step's conclusion and output; the marker names the sub-issue, commit and outcome."""
    outputs = {"publish": "@riley said ``` and <!-- x -->", "verify": ""}
    text = lifecycle.result_comment(work(), 101, SHA, ALL_STEPS, outputs, url="https://r/7")

    assert text.startswith("**Work result: passed.**")
    assert "Merged by #101 as aaaaaaaaaaaa in [the after-merge run](https://r/7)." in text
    assert "- publish: success\n" in text
    assert "- verify: success: `apps` defines no verification check" in text
    assert "- monitor: success: `apps` defines no monitor check" in text
    assert "````\nriley said ``` and &lt;!-- x -->\n````" in text
    assert "verify output" not in text
    assert text.endswith(f"{lifecycle.result_marker(14, SHA, 'passed')}\n")


def test_outputs_lose_their_terminal_colours() -> None:
    """Coloured lines, as some tools print them, show as their text alone."""
    output = "\x1b[0m15:39:52  1 of 2 PASS unique_id [\x1b[32mPASS\x1b[0m in 0.03s]\x1b[?25h"
    text = lifecycle.result_comment(work(), 101, SHA, ALL_STEPS, {"publish": output})

    assert "15:39:52  1 of 2 PASS unique_id [PASS in 0.03s]" in text
    assert "\x1b" not in text
    assert lifecycle.plain_output("no codes [1m]") == "no codes [1m]"


def test_a_failed_result_says_how_to_fix_it() -> None:
    """Later steps did not run; a task's own check is not called missing."""
    steps = {"publish": "success", "verify": "failure"}
    text = lifecycle.result_comment(work(), 101, SHA, steps, {}, checked=("verify",))

    assert text.startswith("**Work result: failed at verify.**")
    assert "line 'Work for #14'" in text
    assert "- verify: failure\n- monitor: skipped\n" in text
    assert "<!-- work-result: 14/" + SHA + " failed-verify -->" in text


def test_the_delivery_comment_lists_the_work() -> None:
    """And asks for the request to be closed, without closing it."""
    second = work(AD_HOC, number=15, task="reports", title="Third report")
    text = lifecycle.delivery_comment(12, [(work(), 101), (second, None)], {15: ("verify",)})

    assert text.startswith("**Request delivered.**")
    assert "- #14 Second report, by #101\n- #15 Third report\n" in text
    assert "- #14: verify, monitor, as `apps` defines no check for them" in text
    assert "#15:" not in text
    assert "Close this request once the requester agrees" in text
    assert "Open questions" not in text
    assert text.endswith(f"{lifecycle.delivery_marker(12)}\n")


def test_the_delivery_comment_gives_the_answers_to_open_questions() -> None:
    """So the requester sees what was settled on their own request."""
    second = work(AD_HOC, number=15, task="reports", title="Third report")
    answers = {14: [(QUESTION, "No, they do not.")], 15: []}

    text = lifecycle.delivery_comment(12, [(work(), 101), (second, 102)], {}, answers)

    assert (
        "Open questions, as the pull requests answered them:\n\n"
        f"- #14: {QUESTION}\n  - No, they do not.\n\n"
    ) in text
    assert "#15: " not in text.split("These stages")[0]


@pytest.mark.parametrize(
    "text",
    [
        lifecycle.result_comment(work(title="@team"), 101, SHA, ALL_STEPS, {"publish": "@a @b"}),
        lifecycle.delivery_comment(12, [(work(title="Ask @riley"), 101)], {}),
        lifecycle.delivery_comment(12, [(work(), 101)], {}, {14: [(QUESTION, "Ask @riley <!--")]}),
    ],
)
def test_comments_mention_nobody_and_are_read_as_nothing(text: str) -> None:
    """No handle is notified, and no comment counts as a link or as evidence."""
    assert "@" not in text
    assert lifecycle.read_work_for(text) == ()
    assert lifecycle.closing_references(text) == ()
    commented = work(pulls=(Pull(102, text, "MERGED", merge_commit=SHA),))
    assert not lifecycle.progress(commented).done


# The status comment (work-status 1.1)


def stage_lines(text: str) -> list[str]:
    """The stage lines of a status comment."""
    return [line for line in text.splitlines() if line.startswith("- ")]


def status_cases() -> list[tuple[str, Progress, str, dict[str, str]]]:
    """A progress in each state a stage can be shown in, on both tracks."""
    failed = {"publish": "success", "verify": "failure", "monitor": "skipped"}
    cases = []
    for track in (PERSISTENT, AD_HOC):
        cases += [
            (track, lifecycle.progress(work(track)), "at spec, current", {"spec": CURRENT}),
            (
                track,
                lifecycle.progress(work(track, pulls=(merged(),), runs=(run(),))),
                "done",
                dict.fromkeys(lifecycle.stages(track), PASSED),
            ),
            (
                track,
                lifecycle.progress(work(track, pulls=(merged(),), runs=(run(steps=failed),))),
                "at verify, blocked",
                {"review": PASSED, "verify": BLOCKED},
            ),
            (
                track,
                lifecycle.progress(
                    work(track, pulls=(Pull(102, "Work for #14", checks=GREEN),)), [at_verify(13)]
                ),
                "at check, waiting",
                {"build": PASSED, "check": WAITING, "review": WAITING},
            ),
        ]
    return cases


@pytest.mark.parametrize(("track", "progress", "heading", "some"), status_cases())
def test_the_status_shows_each_stage_state_on_both_tracks(
    track: str, progress: Progress, heading: str, some: dict[str, str]
) -> None:
    """Every stage of the track in order, with the state the lifecycle gave it."""
    text = lifecycle.status_comment(progress)

    assert text.startswith(f"**Work status: {heading}")
    assert stage_lines(text) == [f"- {stage}: {shown}" for stage, shown in progress.stages]
    assert [line.split(":")[0][2:] for line in stage_lines(text)] == list(lifecycle.stages(track))
    assert all(f"- {stage}: {shown}" in text for stage, shown in some.items())
    assert text.endswith(f"\n\n{lifecycle.status_marker(14)}\n")
    assert "@" not in text and lifecycle.read_work_for(text) == ()


def test_a_waiting_status_names_its_blocker_and_what_is_next() -> None:
    """With the blocker's stage, as the status command prints it."""
    pull = Pull(102, "Work for #14", checks=GREEN)
    text = lifecycle.status_comment(
        lifecycle.progress(work(AD_HOC, pulls=(pull,)), [at_verify(13)])
    )

    assert "Ad hoc track, pull request #102." in text
    assert "Next, check needs: waiting for #13, at verify, blocked\n" in text
    assert "Waiting for #13, at verify, blocked\n" in text
    assert f"`{lifecycle.STATUS_COMMAND} 14`" in text


def test_the_same_evidence_gives_the_same_text() -> None:
    """It holds no time, so a rerun has nothing to edit."""
    first = lifecycle.status_comment(lifecycle.progress(work()))

    assert lifecycle.status_comment(lifecycle.progress(work())) == first


def test_a_sub_issue_whose_blockers_are_done_can_go_ahead() -> None:
    """And a work check that failed before that must be run again."""
    early = Pull(102, "Work for #14", checks=(Check("work", "FAILURE", "2026-12-22T10:30:00Z"),))
    progress = lifecycle.progress(work(pulls=(early,)), [done(13)])

    notes = lifecycle.status_notes(progress, [done(13)], early)

    assert notes[0] == "Every sub-issue this one waited for is done, so it can go ahead."
    assert "push to the pull request or edit" in notes[1]
    assert "can go ahead" in lifecycle.status_comment(progress, notes)
    assert lifecycle.status_notes(progress, [done(13)], None) == notes[:1]
    assert lifecycle.status_notes(progress, [], early) == []
    waiting = lifecycle.progress(work(pulls=(early,)), [done(13), at_verify(15)])
    assert lifecycle.status_notes(waiting, [done(13), at_verify(15)], early) == []


def comment(id_: int, body: str, author: str = "github-actions", role: str = "NONE"):
    """A comment on #14."""
    return lifecycle.IssueComment(id_, body, author, role)


TEXT = lifecycle.status_comment(lifecycle.progress(work()))


@pytest.mark.parametrize(
    ("comments", "expected"),
    [
        ([], lifecycle.StatusEdits(create=True)),
        ([comment(1, "Looks good")], lifecycle.StatusEdits(create=True)),
        ([comment(5, TEXT)], lifecycle.StatusEdits()),
        ([comment(5, TEXT.replace("\n", "\r\n").rstrip())], lifecycle.StatusEdits()),
        (
            [comment(5, TEXT.replace("spec: current", "spec: passed"))],
            lifecycle.StatusEdits(edit=5),
        ),
        (
            [comment(9, TEXT, "alpha-owner", "OWNER"), comment(5, "old\n" + TEXT)],
            lifecycle.StatusEdits(edit=5, delete=(9,)),
        ),
        (
            [comment(5, TEXT), comment(6, TEXT), comment(7, TEXT)],
            lifecycle.StatusEdits(delete=(6, 7)),
        ),
        ([comment(5, TEXT, "riley", "NONE")], lifecycle.StatusEdits(create=True)),
        (
            [comment(4, TEXT, "riley", "CONTRIBUTOR"), comment(5, TEXT)],
            lifecycle.StatusEdits(),
        ),
        ([comment(5, TEXT.replace("14 -->", "15 -->"))], lifecycle.StatusEdits(create=True)),
    ],
    ids=[
        "none",
        "other comments",
        "unchanged",
        "line endings only",
        "edited",
        "duplicate kept oldest",
        "three copies",
        "marker copied by someone without a role",
        "copied marker ignored beside the real one",
        "another sub-issue's marker",
    ],
)
def test_the_status_edits_leave_one_right_comment(
    comments: list, expected: lifecycle.StatusEdits
) -> None:
    """Only counted comments are kept, rewritten or deleted; anyone else's is never touched."""
    edits = lifecycle.status_edits(14, comments, TEXT)

    assert edits == expected
    assert edits.nothing == (expected == lifecycle.StatusEdits())


def test_the_stage_functions_never_receive_comment_text() -> None:
    """Work holds no comments, so no comment, a status comment included, can decide a stage."""
    names = {each.name for each in dataclasses.fields(Work)}

    assert not names & {"comments", "status", "body"}
    assert set(inspect.signature(lifecycle.progress).parameters) == {"work", "blockers", "required"}
    claimed = TEXT.replace("spec: current", "spec: passed")
    assert lifecycle.progress(work(title=claimed)).current == "spec"


# The pull request template (2.3)


def test_the_template_left_as_it_is_is_not_request_work() -> None:
    """Its explanations are hidden, so an untouched body names no sub-issue and answers nothing."""
    root = find_repo_root(Path(__file__))
    body = (root / ".github/pull_request_template.md").read_text(encoding="utf-8")

    assert lifecycle.read_work_for(body) == ()
    assert lifecycle.closing_references(body) == ()
    assert lifecycle.spec_section(body) == ""
    assert lifecycle.decide(Pull(1, body), None, False, (), ()).refusals == ()
    filled = body.replace("## What changed", "Work for #14\n\n## What changed")
    filled = filled.replace("## How it was", f"- {QUESTION} No.\n\n## How it was")
    assert lifecycle.read_work_for(filled) == (14,)
    assert lifecycle.spec_problems(filled, [QUESTION]) == []
