"""Find the sub-issues of request issues on GitHub, as the scripts that plan and update them need.

The shell around ``plan_approval``: it only reads. ``plans.py`` and ``briefs.py`` both use it. It is
a module of its own because ``plans.py`` imports ``briefs.py``, so the reverse would be a cycle.
"""

import json

from plan_approval import SubIssue, read_marker, read_notes
from protect_main import Gh
from request_issue import WORK_LABEL

_LINK_FIELDS = "parent,blockedBy,closedByPullRequestsReferences,comments"


def work_issues(requests: set[int], gh: Gh) -> list[SubIssue]:
    """Find the sub-issues of some requests, open or closed, by their markers.

    Searching by label instead of the parent's sub-issues also finds one that a stopped run created
    but never linked. Each one's comments are read for the notes it was already given.

    Args:
        requests: The request issue numbers.
        gh: Runs one ``gh`` command.
    """
    query = ["issue", "list", "--label", WORK_LABEL, "--state", "all", "--limit", "1000"]
    found = []
    for data in json.loads(gh([*query, "--json", "number,body,state"], None)):
        marker = read_marker(data["body"])
        if not marker or marker[0] not in requests:
            continue
        number = str(data["number"])
        links = json.loads(gh(["issue", "view", number, "--json", _LINK_FIELDS], None))
        pulls = [str(each["number"]) for each in links.get("closedByPullRequestsReferences") or ()]
        open_pull = any(
            json.loads(gh(["pr", "view", pull, "--json", "state"], None))["state"] == "OPEN"
            for pull in pulls
        )
        parent = (links.get("parent") or {}).get("number")
        blocked = tuple(each["number"] for each in (links.get("blockedBy") or {}).get("nodes", ()))
        notes = read_notes([each["body"] for each in links.get("comments") or ()])
        is_open = data["state"] == "OPEN"
        found.append(SubIssue(data["number"], *marker, is_open, parent, blocked, open_pull, notes))
    return found
