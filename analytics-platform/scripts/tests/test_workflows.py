"""The workflows ask for little and run only commands the scripts accept."""

import shlex
from pathlib import Path

import manage
import plans
import protect_main
import pytest
import source_documents
from analytics_core import find_repo_root
from ruamel.yaml import YAML

FOLDER = find_repo_root(Path(__file__)) / ".github/workflows"


def load(name: str) -> dict:
    """Read one workflow file."""
    return YAML(typ="safe", pure=True).load((FOLDER / name).read_text(encoding="utf-8"))


WORKFLOW = load("source-documents.yml")
SCRIPT = "analytics-platform/scripts/source_documents.py"


def commands(job: str) -> list[list[str]]:
    """Return the script's arguments in each step that runs it, up to any pipe."""
    found = []
    for step in WORKFLOW["jobs"][job]["steps"]:
        words = shlex.split(step.get("run", ""))
        if SCRIPT in words:
            arguments = words[words.index(SCRIPT) + 1 :]
            found.append(arguments[: arguments.index("|")] if "|" in arguments else arguments)
    return found


def test_runs_weekly_on_request_and_on_pull_requests() -> None:
    """A pull request runs it only when the job or its inputs change."""
    triggers = WORKFLOW["on"]

    assert set(triggers) == {"schedule", "workflow_dispatch", "pull_request"}
    assert triggers["schedule"][0]["cron"].endswith(" * * 1")
    assert "_example-sops/**" in triggers["pull_request"]["paths"]


def test_only_the_writing_job_may_write_issues() -> None:
    """Nothing may write contents or pull requests."""
    jobs = WORKFLOW["jobs"]

    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert jobs["preview"]["permissions"] == {"contents": "read", "issues": "read"}
    assert jobs["notify"]["permissions"] == {"contents": "read", "issues": "write"}
    assert jobs["preview"]["if"] == "github.event_name == 'pull_request'"
    assert jobs["notify"]["if"] == "github.event_name != 'pull_request'"
    assert "secrets." not in str(WORKFLOW)


def test_the_preview_never_writes() -> None:
    """Only the job that runs outside pull requests passes ``--yes``."""
    parser = source_documents.build_parser()

    [preview] = commands("preview")
    [notify] = commands("notify")

    assert not parser.parse_args(preview).yes
    assert parser.parse_args(notify).yes


def test_runs_that_write_cannot_overlap() -> None:
    """A scheduled and a manual run share a group; previews are grouped by pull request."""
    group = WORKFLOW["concurrency"]["group"]

    assert "github.event_name == 'pull_request' && github.ref || 'issue'" in group


def test_no_job_takes_the_required_checks_name() -> None:
    """A job with that name would satisfy the branch protection."""
    assert protect_main.REQUIRED_CHECK not in WORKFLOW["jobs"]


@pytest.fixture
def cleared_demo() -> dict:
    """The workflow that clears the demo, which clearing removes."""
    if not (FOLDER / "cleared-demo.yml").exists():
        pytest.skip("the demo has been cleared")
    return load("cleared-demo.yml")


@pytest.mark.parametrize("name", ["cleared-demo", "cleared-tasks"])
def test_the_clearing_jobs_start_like_the_main_check(cleared_demo: dict, name: str) -> None:
    """The setup is repeated, so it must not drift; only the steps in between differ."""
    main_steps = load("check.yml")["jobs"][protect_main.REQUIRED_CHECK]["steps"]
    job = cleared_demo["jobs"][name]
    setup = len(main_steps) - 1

    assert job["steps"][:setup] == main_steps[:setup]
    assert job["steps"][-1] == main_steps[-1]


@pytest.mark.parametrize(
    ("name", "tasks", "added"),
    [("cleared-demo", False, ["domain"]), ("cleared-tasks", True, ["domain", "task"])],
)
def test_the_clearing_jobs_apply_the_documented_commands(
    cleared_demo: dict, name: str, tasks: bool, added: list[str]
) -> None:
    """They clear for real, then start over, with arguments the parser accepts."""
    runs = [shlex.split(step.get("run", "")) for step in cleared_demo["jobs"][name]["steps"]]
    script = "analytics-platform/scripts/manage.py"
    clear, *onboards = (
        manage.build_parser().parse_args(words[words.index(script) + 1 :])
        for words in runs
        if script in words
    )

    assert (clear.command, clear.action, clear.yes) == ("demo", "clear", True)
    assert clear.tasks is tasks
    assert [(item.command, item.action) for item in onboards] == [
        (kind, "onboard") for kind in added
    ]


def test_the_clearing_jobs_are_read_only_and_cannot_hide_a_failure(cleared_demo: dict) -> None:
    """They run on every pull request and never stand in for the required check."""
    assert cleared_demo["on"] == {"pull_request": {"branches": ["main"]}}
    assert cleared_demo["permissions"] == {"contents": "read"}
    assert protect_main.REQUIRED_CHECK not in cleared_demo["jobs"]
    assert "continue-on-error" not in str(cleared_demo)
    assert "secrets." not in str(cleared_demo)


APPROVAL = load("plan-approval.yml")


def test_approvals_run_on_new_comments_only() -> None:
    """Editing a comment must not approve anything, and pull request comments are skipped."""
    assert APPROVAL["on"] == {"issue_comment": {"types": ["created"]}}
    condition = APPROVAL["jobs"]["create"]["if"]
    assert "!github.event.issue.pull_request" in condition
    assert "startsWith(github.event.comment.body, '/approve-plan')" in condition


def test_approvals_ask_for_little_and_take_no_comment_text() -> None:
    """Only the issue number and the comment's id reach the script, through the environment."""
    job = APPROVAL["jobs"]["create"]
    assert APPROVAL["permissions"] == {"contents": "read"}
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert "secrets." not in str(APPROVAL)
    assert job["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "ISSUE": "${{ github.event.issue.number }}",
        "TRIGGER": "${{ github.event.comment.id }}",
    }
    runs = " ".join(step.get("run", "") for step in job["steps"])
    assert "${{" not in runs
    assert "comment" not in runs
    assert protect_main.REQUIRED_CHECK not in APPROVAL["jobs"]


def test_runs_for_one_request_do_not_overlap() -> None:
    """Two runs at once could create a sub-issue twice, or close one an approval is creating."""
    for workflow in (APPROVAL, CLOSING):
        assert workflow["concurrency"] == {
            "group": "request-${{ github.event.issue.number }}",
            "cancel-in-progress": False,
        }


def test_the_approval_job_runs_a_command_the_script_accepts() -> None:
    """The arguments must parse, and creation must be confirmed."""
    steps = APPROVAL["jobs"]["create"]["steps"]
    script = "analytics-platform/scripts/plans.py"
    [words] = [shlex.split(s["run"]) for s in steps if script in s.get("run", "")]
    given = {"$ISSUE": "1", "$TRIGGER": "7975902934"}
    args = plans.build_parser().parse_args(
        [given.get(word, word) for word in words[words.index(script) + 1 :]]
    )
    assert (args.command, args.issue, args.yes, args.reply) == ("create", 1, True, True)
    assert args.trigger == 7975902934


CLOSING = load("request-closed.yml")


def test_closing_runs_when_a_request_is_closed() -> None:
    """Only for issues labeled as requests."""
    assert CLOSING["on"] == {"issues": {"types": ["closed"]}}
    assert CLOSING["jobs"]["close"]["if"] == "contains(github.event.issue.labels.*.name, 'request')"


def test_closing_asks_for_little_and_takes_no_text() -> None:
    """Only the issue number reaches the script, through the environment."""
    job = CLOSING["jobs"]["close"]
    assert CLOSING["permissions"] == {"contents": "read"}
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert "secrets." not in str(CLOSING)
    assert job["env"]["ISSUE"] == "${{ github.event.issue.number }}"
    runs = " ".join(step.get("run", "") for step in job["steps"])
    assert "${{" not in runs
    assert protect_main.REQUIRED_CHECK not in CLOSING["jobs"]


def test_the_closing_job_runs_a_command_the_script_accepts() -> None:
    """The arguments must parse, and closing must be confirmed and replied to."""
    steps = CLOSING["jobs"]["close"]["steps"]
    script = "analytics-platform/scripts/plans.py"
    [words] = [shlex.split(s["run"]) for s in steps if script in s.get("run", "")]
    args = plans.build_parser().parse_args(
        ["1" if word == "$ISSUE" else word for word in words[words.index(script) + 1 :]]
    )
    assert (args.command, args.issue, args.yes, args.reply) == ("close", 1, True, True)
