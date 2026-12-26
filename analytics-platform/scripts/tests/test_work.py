"""Tests for the work commands, with a simulated GitHub and a substituted runner."""

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import lifecycle
import pytest
import work
from lifecycle import QUESTIONS_HEADING

SHA = "a" * 40
FIX = "c" * 40
QUESTION = "For the requester: Do returns count?"
ANSWERED = f"Work for #14\n\n## Spec\n\n- {QUESTION} No.\n"
NOTHING_TO_PUBLISH = "No publish step is defined, so there was nothing to publish.\n"
PASSED = {"publish": "success", "verify": "success", "monitor": "success"}


def sub_issue(number: int, item: str, task: str, blocked: Sequence[int] = ()) -> dict:
    """A sub-issue of request 12, as plan approval leaves it."""
    body = (
        f"Part of #12, plan 1: https://c/1\n\n**{task}**, domain **alpha**\n\n"
        f"{QUESTIONS_HEADING}\n\n- {QUESTION}\n\n<!-- request-work: 12/{item} {'0' * 64} -->\n"
    )
    return {
        "number": number,
        "title": f"{item.title()} report",
        "body": body,
        "state": "OPEN",
        "labels": [{"name": "request-work"}],
        "comments": [],
        "parent": 12,
        "blocked": list(blocked),
    }


@pytest.fixture
def github(fake_github: type) -> Any:
    """Request 12 with a persistent sub-issue, 13, and an ad hoc one, 14, that waits for it."""
    request = {"number": 12, "title": "Orders", "body": "", "state": "OPEN", "comments": []}
    request["labels"] = [{"name": "request"}]
    return fake_github(
        request, sub_issue(13, "first", "apps"), sub_issue(14, "second", "reports", [13])
    )


def done(gh: Any, issue: int = 13, pull: int = 101, sha: str = SHA) -> None:
    """Merge a pull request for a sub-issue and record a passing after-merge run."""
    gh.add_pull(pull, f"Work for #{issue}\n\n## Spec\n\n- {QUESTION} No.\n")
    gh.merge(pull, sha)
    gh.add_run(sha, PASSED)


@pytest.fixture
def run(tmp_path: Path, make_files: Callable[..., dict[str, str]], capsys) -> Callable[..., Any]:
    """Run ``work.py`` in the made-up repository; return its exit code, output and errors."""
    for name, text in make_files().items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")

    def call(*args: str, gh: Any, runner: work.Runner | None = None) -> tuple[int, str, str]:
        capsys.readouterr()
        code = work.main(["--root", str(tmp_path), *args], gh, runner or fail_runner)
        out = capsys.readouterr()
        return code, out.out, out.err

    return call


def comments(gh: Any, number: int) -> list[str]:
    """The bodies of an issue's comments, other than its status comment."""
    marker = lifecycle.status_marker(number)
    return [each["body"] for each in gh.issues[number]["comments"] if marker not in each["body"]]


def statuses(gh: Any, number: int) -> list[str]:
    """The bodies of an issue's status comments."""
    marker = lifecycle.status_marker(number)
    return [each["body"] for each in gh.issues[number]["comments"] if marker in each["body"]]


def only_status(gh: Any) -> bool:
    """Whether every change made was to a status comment."""
    for words in gh.changes:
        if words[:2] == ["issue", "comment"]:
            if not statuses(gh, int(words[2])):
                return False
        elif words[:2] != ["api", "--method"]:
            return False
    return True


def fail_runner(command: Sequence[str], cwd: Path) -> tuple[int, str]:
    """A runner for commands that must run nothing."""
    raise AssertionError(f"nothing should run, but {command} did")


# check (3.1)


def test_a_pull_request_that_may_serve_its_sub_issue_passes(run, github: Any) -> None:
    """Its blocker is done, its question answered, and it changes nothing."""
    done(github)
    github.add_pull(102, ANSWERED)

    code, out, _ = run("check", "102", gh=github)

    assert code == 0
    assert out.splitlines() == [
        "Work check for #102: passed",
        "  ok: it serves #14",
        "  ok: no other open pull request serves it",
        "  ok: every open question is answered",
        "  ok: every blocker is done",
        "Wrote the status comment on #14",
    ]
    assert only_status(github) and comments(github, 14) == []


def test_a_pull_request_without_a_work_for_line_passes(run, github: Any) -> None:
    """It is not request work."""
    github.add_pull(102, "## What changed\n\nThe README.\n")

    assert run("check", "102", gh=github)[:2] == (
        0,
        "Work check for #102: passed\n  ok: no 'Work for' line: it is not request work\n",
    )


@pytest.mark.parametrize(
    ("body", "setup", "refusal"),
    [
        ("Work for #14\nWork for #13", None, "it names #14, #13"),
        ("Work for #12", None, "#12 is not a sub-issue of a request"),
        (ANSWERED, "closed", "#14 is closed"),
        (ANSWERED + "Closes #14\n", None, "it closes #14 on merge"),
        (ANSWERED, "other", "#14 already has an open pull request: #99"),
        ("Work for #14\n", None, f"the spec section does not repeat the question: {QUESTION}"),
        (ANSWERED, "failed", "waiting for #13, at verify, blocked"),
        (ANSWERED, "merged", "waiting for #13, at publish"),
    ],
)
def test_each_refusal_fails_the_check(
    run, github: Any, body: str, setup: str | None, refusal: str
) -> None:
    """With the reason, and nothing changed."""
    if setup != "failed" and setup != "merged":
        done(github)
    if setup == "closed":
        github.issues[14]["state"] = "CLOSED"
    if setup == "other":
        github.add_pull(99, "Work for #14")
    if setup in ("failed", "merged"):
        github.add_pull(101, "Work for #13")
        github.merge(101, SHA)
    if setup == "failed":
        github.add_run(SHA, {"publish": "success", "verify": "failure", "monitor": "skipped"})
    github.add_pull(102, body)

    code, out, _ = run("check", "102", gh=github)

    assert code == 1
    assert "Work check for #102: refused" in out
    assert f"  refused: {refusal}" in out
    assert only_status(github)


def test_a_run_that_is_not_the_after_merge_run_is_no_evidence(run, github: Any) -> None:
    """A passing run on another branch does not make the blocker done."""
    github.add_pull(101, "Work for #13")
    github.merge(101, SHA)
    github.add_run(SHA, PASSED, head_branch="fake")
    github.add_pull(102, ANSWERED)

    assert run("check", "102", gh=github)[0] == 1


def test_a_gh_failure_fails_the_check(run, github: Any) -> None:
    """A pull request it cannot read is not passed."""
    code, _, err = run("check", "404", gh=github)

    assert code == 1 and "gh failed: no pull request 404" in err


def test_without_gh_it_says_what_it_needs(run) -> None:
    """Rather than a traceback."""

    def missing(words: Sequence[str], body: str | None) -> str:
        raise FileNotFoundError("gh")

    code, _, err = run("check", "1", gh=missing)

    assert code == 1 and "this needs the gh CLI" in err


def test_a_pull_request_closed_without_a_merge_leaves_the_status(run, github: Any) -> None:
    """It decides nothing, and the sub-issue's status stops showing it."""
    github.add_pull(102, ANSWERED)
    run("check", "102", gh=github)
    github.pulls[102]["state"] = "CLOSED"
    github.changes.clear()

    code, out, _ = run("check", "102", gh=github)

    assert code == 0
    assert out.splitlines()[0] == "#102 was closed without a merge: nothing to check."
    [status] = statuses(github, 14)
    assert "#102" not in status
    assert only_status(github)


def test_a_closed_pull_request_of_a_closed_sub_issue_changes_nothing(run, github: Any) -> None:
    """A sub-issue closed with its request keeps the status it had."""
    github.add_pull(102, ANSWERED, state="CLOSED")
    github.issues[14]["state"] = "CLOSED"

    assert run("check", "102", gh=github)[0] == 0
    assert github.changes == []


def test_a_merged_pull_request_is_left_to_the_after_merge_run(run, github: Any) -> None:
    """Its status is written once the remaining stages have run."""
    done(github)
    github.changes.clear()

    code, out, _ = run("check", "101", gh=github)

    assert code == 0 and github.changes == []
    assert "#101 is merged: the after-merge run reports its stages." in out


# The status comment (work-status 1.2)


def test_the_first_work_check_writes_the_status(run, github: Any) -> None:
    """Spec is current while the question is unanswered, and nothing else changes."""
    github.add_pull(102, "Work for #14\n")

    assert run("check", "102", gh=github)[0] == 1

    [status] = statuses(github, 14)
    assert status.startswith("**Work status: at spec, current.**")
    assert "Ad hoc track, pull request #102." in status
    assert [words[:3] for words in github.changes] == [["issue", "comment", "14"]]


def test_an_unchanged_rerun_edits_nothing(run, github: Any) -> None:
    """The same evidence gives the same comment."""
    github.add_pull(102, ANSWERED)
    run("check", "102", gh=github)
    github.changes.clear()

    code, out, _ = run("check", "102", gh=github)

    assert code == 1 and github.changes == []
    assert "The status comment on #14 is already right." in out
    assert len(statuses(github, 14)) == 1


def test_an_edited_status_is_rewritten_and_decides_nothing(run, github: Any) -> None:
    """Claiming every stage passed changes no stage, and the next run puts the evidence back."""
    done(github)
    github.add_pull(102, "Work for #14\n")
    run("check", "102", gh=github)
    [status] = github.issues[14]["comments"]
    written = status["body"]
    status["body"] = written.replace("at spec, current", "done").replace(": waiting", ": passed")
    github.changes.clear()

    code, out, _ = run("check", "102", gh=github)

    assert code == 1 and "Rewrote the status comment on #14" in out
    assert [words[:3] for words in github.changes] == [["api", "--method", "PATCH"]]
    assert statuses(github, 14) == [written]


def test_duplicates_left_by_a_cancelled_run_are_repaired(run, github: Any) -> None:
    """The oldest is kept and rewritten, the rest deleted; a copied marker is left alone."""
    github.add_pull(102, ANSWERED)
    marker = f"stale\n\n{lifecycle.status_marker(14)}\n"
    github.say(14, marker, "github-actions")
    copied = github.say(14, marker, "riley")
    github.say(14, marker, "github-actions")

    code, out, _ = run("check", "102", gh=github)

    assert code == 1 and "Rewrote the status comment on #14, removing 1 extra" in out
    bodies = [(each["author"]["login"], each["body"]) for each in github.issues[14]["comments"]]
    assert bodies[0][0] == "github-actions" and bodies[0][1].startswith("**Work status:")
    assert bodies[1] == ("riley", marker)
    assert len(bodies) == 2 and github.issues[14]["comments"][1]["url"] == copied


def test_a_status_written_while_checks_run(run, github: Any) -> None:
    """The work check counts its own result; the main check is named as not finished."""
    done(github)
    github.add_pull(102, ANSWERED)

    assert run("check", "102", gh=github)[0] == 0

    [status] = statuses(github, 14)
    assert "- check: current\n" in status
    assert "Next, check needs: not finished: check\n" in status
    assert "work" not in status.split("Next,")[1].split("\n")[0]


def test_a_status_that_cannot_be_written_does_not_change_the_check(run, github: Any) -> None:
    """The decision stands, and the log says the comment was not written."""
    done(github)
    github.add_pull(102, ANSWERED)

    def refusing(words: Sequence[str], body: str | None) -> str:
        if list(words[:2]) == ["issue", "comment"]:
            raise subprocess.CalledProcessError(1, ["gh"], stderr="Resource not accessible\n")
        return github(words, body)

    code, out, _ = run("check", "102", gh=refusing)

    assert code == 0 and "Work check for #102: passed" in out
    assert "Note: the status comment on #14 was not written: Resource not accessible" in out
    assert statuses(github, 14) == []


# status (3.2)


def test_status_prints_the_stages_and_changes_nothing(run, github: Any) -> None:
    """A comment claiming a stage changes nothing either."""
    github.add_pull(102, ANSWERED, statusCheckRollup=[{"name": "check", "conclusion": "SUCCESS"}])
    github.say(14, "verify passed!", "riley")

    code, out, _ = run("status", "14", gh=github)

    assert code == 0
    assert out.splitlines()[:12] == [
        "#14, ad hoc track, pull request #102",
        "  spec: passed",
        "  build: passed",
        "  check: waiting",
        "  review: waiting",
        "  verify: waiting",
        "Next, check needs: waiting for #13, at spec",
        "Waiting for #13, at spec",
        "",
        "The status comment for #14, not written: run again with --yes to write it.",
        "",
        "**Work status: at check, waiting.**",
    ]
    assert github.changes == []


def test_status_says_when_a_check_ran_too_early(run, github: Any) -> None:
    """The check ran before the blocker's run finished: push or edit again."""
    done(github)
    early = {"name": "work", "conclusion": "FAILURE", "completedAt": "2026-12-23T10:59:00Z"}
    github.add_pull(102, ANSWERED, statusCheckRollup=[early])

    code, out, _ = run("status", "14", gh=github)

    assert code == 0
    assert "Next, check needs: failed: work; not finished: check" in out
    assert "so it can go ahead.\nThe work check ran before" in out
    assert "edit its body to run it again.\n\nThe status comment for #14, not written" in out
    assert github.changes == []


def test_status_of_a_done_sub_issue(run, github: Any) -> None:
    """Every stage passed, whether or not the sub-issue was closed."""
    done(github)

    code, out, _ = run("status", "13", gh=github)

    assert code == 0 and out.splitlines()[0] == "#13, persistent track, pull request #101"
    assert "\nDone: every stage passed.\n" in out
    assert out.rstrip().endswith(lifecycle.status_marker(13))


def test_status_of_an_issue_that_is_not_request_work(run, github: Any) -> None:
    """It is refused, with or without confirmation, and nothing is written."""
    for args in (["status", "12"], ["status", "12", "--yes"]):
        code, _, err = run(*args, gh=github)

        assert code == 1 and "#12 is not a sub-issue of a request" in err
    assert github.changes == []


def test_status_yes_writes_the_comment_the_preview_showed(run, github: Any) -> None:
    """For a sub-issue made before status comments; a second run edits nothing."""
    _, preview, _ = run("status", "13", gh=github)
    assert github.changes == []

    code, out, _ = run("status", "13", "--yes", gh=github)

    assert code == 0 and "Wrote the status comment on #13" in out
    [status] = statuses(github, 13)
    assert preview.endswith(status)
    github.changes.clear()
    assert "already right" in run("status", "13", "--yes", gh=github)[1]
    assert github.changes == []


# find (3.5 runs it in the first job)


def test_find_prints_the_sub_issue_of_a_merge(run, github: Any) -> None:
    """As lines for the workflow's outputs."""
    done(github)

    assert run("find", SHA, gh=github)[:2] == (0, "issue=13\nrequest=12\ntrack=persistent\n")


@pytest.mark.parametrize("body", ["No line.", "Work for #12"])
def test_find_prints_nothing_for_other_merges(run, github: Any, body: str) -> None:
    """Then the after-merge job does not run."""
    github.add_pull(101, body)
    github.merge(101, SHA)

    code, out, err = run("find", SHA, gh=github)

    assert (code, out) == (0, "") and "Not request work" in err


def test_a_commit_must_be_hexadecimal(run, github: Any) -> None:
    """Nothing else can reach a gh call."""
    with pytest.raises(SystemExit):
        run("find", "main; rm -rf /", gh=github)


# run (3.3)


class Recorder:
    """A runner that records what it runs and fails at one call."""

    def __init__(self, fail_at: int = 0) -> None:
        """Fail at that call, counted from one; never with 0."""
        self.fail_at = fail_at
        self.commands: list[list[str]] = []

    def __call__(self, command: Sequence[str], cwd: Path) -> tuple[int, str]:
        """Record one command."""
        self.commands.append(list(command[1:]))
        failed = len(self.commands) == self.fail_at
        return (1, "it broke\n") if failed else (0, f"ran {command[1]}\n")


@pytest.fixture
def merged(github: Any) -> Any:
    """Sub-issue 13's pull request is merged, and its run has not finished."""
    github.add_pull(101, "Work for #13")
    github.merge(101, SHA)
    return github


def test_publish_runs_its_steps_on_throwaway_data(run, merged: Any, tmp_path: Path) -> None:
    """It writes the output for the result comment."""
    recorder = Recorder()
    log = tmp_path / "logs" / "publish.log"

    code, out, _ = run("run", "publish", SHA, "--log", str(log), gh=merged, runner=recorder)

    assert code == 0
    assert len(recorder.commands) == len(work.PUBLISH_STEPS)
    assert all("{data}" not in " ".join(each) for each in recorder.commands)
    ran = "".join(f"ran {each[0]}\n" for each in work.PUBLISH_STEPS)
    assert log.read_text(encoding="utf-8") == (ran or NOTHING_TO_PUBLISH)
    assert merged.changes == []


@pytest.mark.skipif(not work.PUBLISH_STEPS, reason="no publish step is defined")
def test_a_failing_publish_fails_and_stops(run, merged: Any, tmp_path: Path) -> None:
    """The steps after the failing one do not run."""
    recorder = Recorder(fail_at=1)
    log = tmp_path / "publish.log"

    code, out, _ = run("run", "publish", SHA, "--log", str(log), gh=merged, runner=recorder)

    assert code == 1 and len(recorder.commands) == 1
    assert "it broke" in log.read_text(encoding="utf-8")
    assert "publish failed: exit code 1" in out


def test_publish_without_steps_passes_and_says_so(run, merged: Any, monkeypatch) -> None:
    """As after the demo's tasks are cleared."""
    monkeypatch.setattr(work, "PUBLISH_STEPS", ())

    code, out, _ = run("run", "publish", SHA, gh=merged)

    assert (code, out) == (0, NOTHING_TO_PUBLISH)


@pytest.mark.parametrize("stage", ["verify", "monitor"])
def test_a_stage_without_a_task_check_passes_and_says_so(run, merged: Any, stage: str) -> None:
    """Nothing runs."""
    code, out, _ = run("run", stage, SHA, gh=merged)

    assert code == 0
    named = {"verify": "verification check", "monitor": "monitor check"}[stage]
    assert out == f"`apps` defines no {named}, so {stage} passed without one.\n"


def test_a_task_check_runs_when_one_is_defined(run, merged: Any, monkeypatch) -> None:
    """Its exit code decides."""
    monkeypatch.setattr(work, "TASK_CHECKS", {("apps", "verify"): ("-m", "pytest", "x")})
    recorder = Recorder(fail_at=1)

    assert run("run", "verify", SHA, gh=merged, runner=recorder)[0] == 1
    assert recorder.commands == [["-m", "pytest", "x"]]


def test_a_stage_outside_the_track_is_refused(run, github: Any) -> None:
    """Ad hoc work is neither published nor monitored."""
    github.add_pull(102, ANSWERED)
    github.merge(102, FIX)

    code, _, err = run("run", "publish", FIX, gh=github)

    assert code == 1 and "publish is not a stage of the ad_hoc track" in err


def test_a_commit_that_is_not_request_work_is_refused(run, github: Any) -> None:
    """There is no task to run anything for."""
    code, _, err = run("run", "verify", SHA, gh=github)

    assert code == 1 and f"no pull request was merged as {SHA}" in err


# close (3.4)


def close(run: Callable[..., Any], gh: Any, sha: str, run_id: int, logs: Path | None = None):
    """Run what the last step of the after-merge workflow runs."""
    extra = ["--logs", str(logs)] if logs else []
    return run("close", sha, "--run", str(run_id), *extra, gh=gh)


def test_a_persistent_pass_closes_the_sub_issue(run, merged: Any, tmp_path: Path) -> None:
    """With one comment that gives each stage and its output; the request is not done yet."""
    (tmp_path / "publish.log").write_text("Published 3 mart(s)\n", encoding="utf-8")
    passed = merged.add_run(SHA, PASSED | {"close": ""}, status="in_progress")

    code, out, _ = close(run, merged, SHA, passed["id"], tmp_path)

    assert code == 0
    [result] = comments(merged, 13)
    assert result.startswith("**Work result: passed.**")
    assert "- verify: success: `apps` defines no verification check" in result
    assert "Published 3 mart(s)" in result
    assert (merged.issues[13]["state"], merged.issues[13]["stateReason"]) == (
        "CLOSED",
        "COMPLETED",
    )
    assert "Request #12 still has open work: #14" in out
    assert comments(merged, 12) == []
    [status] = statuses(merged, 13)
    assert status.startswith("**Work status: done.**")


def test_an_ad_hoc_pass_closes_the_last_sub_issue_and_tells_the_request(run, github: Any) -> None:
    """The request gets one delivery comment and stays open; a rerun posts nothing new."""
    done(github)
    first = github.runs[-1]["id"]
    assert close(run, github, SHA, first)[0] == 0
    github.add_pull(102, ANSWERED)
    github.merge(102, FIX)
    second = github.add_run(FIX, {"publish": "skipped", "verify": "success", "monitor": "skipped"})

    assert close(run, github, FIX, second["id"])[0] == 0

    [result] = comments(github, 14)
    assert "- verify: success" in result and "publish" not in result
    assert github.issues[14]["state"] == "CLOSED"
    [delivered] = comments(github, 12)
    assert delivered.startswith("**Request delivered.**")
    assert "- #13 First report, by #101\n- #14 Second report, by #102\n" in delivered
    assert f"- #13: {QUESTION}\n  - No.\n- #14: {QUESTION}\n  - No.\n" in delivered
    assert github.issues[12]["state"] == "OPEN"
    github.changes.clear()

    code, out, _ = close(run, github, FIX, second["id"])

    assert code == 0 and github.changes == []
    assert "Nothing changed: this run was already reported." in out


@pytest.mark.parametrize(
    ("steps", "stage"),
    [
        ({"publish": "failure", "verify": "skipped", "monitor": "skipped"}, "publish"),
        ({"publish": "success", "verify": "failure", "monitor": "skipped"}, "verify"),
        ({"publish": "success", "verify": "success", "monitor": "failure"}, "monitor"),
        ({"publish": "success", "verify": "success"}, "monitor"),
    ],
)
def test_a_failure_at_any_stage_leaves_the_sub_issue_open(
    run, merged: Any, steps: dict, stage: str
) -> None:
    """With the failed stage named; downstream work stays blocked."""
    failed = merged.add_run(SHA, steps)

    assert close(run, merged, SHA, failed["id"])[0] == 0

    [result] = comments(merged, 13)
    assert result.startswith(f"**Work result: failed at {stage}.**")
    [status] = statuses(merged, 13)
    assert status.startswith(f"**Work status: at {stage}, blocked.**")
    assert merged.issues[13]["state"] == "OPEN"
    merged.add_pull(102, ANSWERED)
    assert run("check", "102", gh=merged)[0] == 1


def test_an_ad_hoc_failure_leaves_it_open(run, github: Any) -> None:
    """Its only after-merge stage is verify."""
    github.add_pull(102, ANSWERED)
    github.merge(102, FIX)
    failed = github.add_run(FIX, {"verify": "failure"})

    assert close(run, github, FIX, failed["id"])[0] == 0

    assert comments(github, 14)[0].startswith("**Work result: failed at verify.**")
    assert github.issues[14]["state"] == "OPEN"


def test_a_fix_after_a_failure_is_reported_and_closes_it(run, merged: Any) -> None:
    """The second merge has its own run and its own result."""
    failed = merged.add_run(SHA, {"publish": "failure"})
    close(run, merged, SHA, failed["id"])
    merged.add_pull(103, "Work for #13")
    merged.merge(103, FIX)
    fixed = merged.add_run(FIX, PASSED)

    assert close(run, merged, FIX, fixed["id"])[0] == 0

    assert len(comments(merged, 13)) == 2
    assert merged.issues[13]["state"] == "CLOSED"


def test_a_run_that_is_not_the_after_merge_run_is_refused(run, merged: Any) -> None:
    """A run on another branch cannot close a sub-issue."""
    fake = merged.add_run(SHA, PASSED, head_branch="fake")

    code, _, err = close(run, merged, SHA, fake["id"])

    assert code == 1 and f"is not the after-merge run for {SHA}" in err
    assert merged.changes == []


def test_the_last_blocker_done_tells_the_work_that_waited(run, github: Any) -> None:
    """It can go ahead, and its pull request's failed work check must be run again."""
    early = {"name": "work", "conclusion": "FAILURE", "completedAt": "2026-12-23T10:59:00Z"}
    github.add_pull(102, ANSWERED, statusCheckRollup=[early])
    done(github)

    code, out, _ = close(run, github, SHA, github.runs[-1]["id"])

    assert code == 0 and "Wrote the status comment on #14" in out
    [status] = statuses(github, 14)
    assert "Every sub-issue this one waited for is done, so it can go ahead." in status
    assert "push to the pull request or edit its body to run it again." in status
    assert "Waiting for" not in status


def test_another_blocker_left_is_named(run, github: Any) -> None:
    """With its stage; the sub-issue it blocks does not go ahead yet."""
    github.issues[15] = sub_issue(15, "third", "apps")
    github.issues[14]["blocked"] = [13, 15]
    done(github)

    assert close(run, github, SHA, github.runs[-1]["id"])[0] == 0

    [status] = statuses(github, 14)
    assert "Waiting for #15, at spec\n" in status
    assert "#13" not in status and "can go ahead" not in status
    assert statuses(github, 15) == []


def test_a_closed_sub_issue_that_waited_is_left_alone(run, github: Any) -> None:
    """Only open sub-issues get a status."""
    github.issues[14]["state"] = "CLOSED"
    done(github)

    assert close(run, github, SHA, github.runs[-1]["id"])[0] == 0

    assert statuses(github, 14) == []


def test_closing_a_merge_that_is_not_request_work_does_nothing(run, github: Any) -> None:
    """Platform pull requests merge without a sub-issue."""
    github.add_pull(101, "No line.")
    github.merge(101, SHA)

    code, out, _ = close(run, github, SHA, 1)

    assert code == 0 and github.changes == []
    assert "Nothing to close" in out


def test_the_real_runner_returns_the_output(tmp_path: Path) -> None:
    """And its exit code."""
    code, output = work.run_command(["git", "--version"], tmp_path)

    assert code == 0 and output.startswith("git version")
    with pytest.raises(FileNotFoundError):
        work.run_command(["no-such-program-here"], tmp_path)
