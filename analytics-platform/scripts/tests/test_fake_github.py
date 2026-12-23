"""Tests for the simulated GitHub that the journey tests drive, so they can trust it."""

import json
import subprocess
from typing import Any

import pytest


def view(gh: Any, number: int) -> dict:
    """Read an issue back as ``gh issue view`` gives it."""
    return json.loads(gh(["issue", "view", str(number), "--json", "body"], None))


def test_an_issue_reads_back_as_it_was_created(fake_github: type) -> None:
    """With several labels, once they exist, and without a parent."""
    gh = fake_github()
    gh(["label", "create", "request", "--force"], None)
    gh(["label", "create", "needs-clarification", "--force"], None)

    url = gh(
        ["issue", "create", "--title", "Orders", "--body-file", "-"]
        + ["--label", "request", "--label", "needs-clarification"],
        "Body.",
    )

    assert url == "https://github.com/o/r/issues/1\n"
    issue = view(gh, 1)
    assert (issue["title"], issue["body"], issue["state"]) == ("Orders", "Body.", "OPEN")
    assert [label["name"] for label in issue["labels"]] == ["request", "needs-clarification"]
    assert issue["parent"] is None and issue["url"] == url.strip()


def test_a_label_must_exist(fake_github: type) -> None:
    """As on GitHub, which refuses a label nobody created."""
    gh = fake_github()

    with pytest.raises(subprocess.CalledProcessError):
        gh(["issue", "create", "--title", "T", "--body-file", "-", "--label", "request"], "B")


def test_an_edit_changes_title_body_and_labels(fake_github: type) -> None:
    """Other labels stay."""
    gh = fake_github(
        {"number": 4, "title": "Old", "body": "Old.", "state": "OPEN", "comments": []}
        | {"labels": [{"name": "request"}, {"name": "needs-clarification"}, {"name": "mine"}]}
    )

    gh(
        ["issue", "edit", "4", "--title", "New", "--body-file", "-"]
        + ["--remove-label", "needs-clarification"],
        "New.",
    )

    issue = view(gh, 4)
    assert (issue["title"], issue["body"]) == ("New", "New.")
    assert [label["name"] for label in issue["labels"]] == ["request", "mine"]
    gh(["issue", "edit", "4", "--add-label", "needs-clarification"], None)
    assert gh.label_names(gh.issues[4])[-1] == "needs-clarification"


def test_comments_come_in_order_with_who_posted_them(fake_github: type) -> None:
    """The account running commands is trusted; someone in GitHub web is whoever they are."""
    gh = fake_github({"number": 1, "title": "T", "body": "", "state": "OPEN", "labels": []})

    mine = gh(["issue", "comment", "1", "--body-file", "-"], "From the command.")
    theirs = gh.say(1, "From the web.", "riley", edited=True)

    first, second = view(gh, 1)["comments"]
    assert mine.strip() == first["url"] and theirs == second["url"]
    assert (first["author"]["login"], first["authorAssociation"]) == ("alpha-owner", "OWNER")
    assert (second["author"]["login"], second["authorAssociation"]) == ("riley", "NONE")
    assert second["includesCreatedEdit"] and first["createdAt"] < second["createdAt"]


def test_a_list_follows_state_and_label(fake_github: type) -> None:
    """Open is the default, as for ``gh``."""
    gh = fake_github(
        {"number": 1, "state": "OPEN", "labels": [{"name": "request"}]},
        {"number": 2, "state": "CLOSED", "labels": [{"name": "request"}]},
        {"number": 3, "state": "OPEN", "labels": []},
    )

    def listed(*words: str) -> list[int]:
        return [item["number"] for item in json.loads(gh(["issue", "list", *words], None))]

    assert listed("--label", "request") == [1]
    assert listed("--label", "request", "--state", "all") == [1, 2]
    gh.unlabel(1, "request")
    assert listed("--label", "request", "--state", "open") == []


def test_an_unknown_call_fails_the_test(fake_github: type) -> None:
    """A script must not rely on something that is not simulated."""
    gh = fake_github()

    with pytest.raises(AssertionError, match="does not know"):
        gh(["repo", "delete"], None)
    with pytest.raises(subprocess.CalledProcessError):
        gh(["issue", "view", "9", "--json", "body"], None)


def test_a_closed_issue_keeps_why(fake_github: type) -> None:
    """As ``gh issue view`` gives it in ``stateReason``; completed unless said otherwise."""
    gh = fake_github(
        {"number": 1, "title": "T", "body": "", "state": "OPEN", "labels": []},
        {"number": 2, "title": "T", "body": "", "state": "OPEN", "labels": []},
    )

    gh(["issue", "close", "1", "--reason", "not planned", "--comment", "Dropped."], None)
    gh(["issue", "close", "2"], None)

    first, second = view(gh, 1), view(gh, 2)
    assert (first["state"], first["stateReason"]) == ("CLOSED", "NOT_PLANNED")
    assert [comment["body"] for comment in first["comments"]] == ["Dropped."]
    assert second["stateReason"] == "COMPLETED"


def test_pull_requests_and_runs_read_back(fake_github: type) -> None:
    """As ``gh pr`` and the REST API give them, so the work commands can find their evidence."""
    gh = fake_github()
    gh.add_pull(7, "Work for #3")
    gh.add_pull(8, "Other", "CLOSED")
    gh.merge(7, "abc")
    gh.add_run("abc", {"publish": "success"})

    listed = json.loads(gh(["pr", "list", "--state", "all", "--json", "number"], None))
    assert [pull["number"] for pull in listed] == [7, 8]
    assert json.loads(gh(["pr", "list"], None)) == []
    viewed = json.loads(gh(["pr", "view", "7", "--json", "state"], None))
    assert (viewed["state"], viewed["mergeCommit"]) == ("MERGED", {"oid": "abc"})
    [found] = json.loads(gh(["api", "repos/{owner}/{repo}/commits/abc/pulls"], None))
    assert (found["number"], found["merge_commit_sha"]) == (7, "abc")
    runs = "repos/{owner}/{repo}/actions/workflows/work-merged.yml/runs?head_sha="
    [run] = json.loads(gh(["api", runs + "abc"], None))["workflow_runs"]
    assert json.loads(gh(["api", runs + "other"], None))["workflow_runs"] == []
    jobs = json.loads(gh(["api", f"repos/{{owner}}/{{repo}}/actions/runs/{run['id']}/jobs"], None))
    assert jobs["jobs"][-1]["steps"] == [{"name": "publish", "conclusion": "success"}]
    with pytest.raises(subprocess.CalledProcessError):
        gh(["pr", "view", "9", "--json", "state"], None)
    with pytest.raises(AssertionError, match="does not know"):
        gh(["api", "repos/{owner}/{repo}/hooks"], None)


def test_comments_on_a_sub_issue_read_back_in_order(fake_github: type) -> None:
    """Creation and closing read them to avoid saying the same thing twice."""
    gh = fake_github({"number": 1, "title": "T", "body": "", "state": "OPEN", "labels": []})
    gh(["label", "create", "request-work", "--force"], None)
    gh(["issue", "create", "--title", "W", "--body-file", "-", "--label", "request-work"], "B")

    gh(["issue", "comment", "2", "--body", "One."], None)
    gh(["issue", "comment", "2", "--body-file", "-"], "Two.")

    assert [comment["body"] for comment in view(gh, 2)["comments"]] == ["One.", "Two."]
