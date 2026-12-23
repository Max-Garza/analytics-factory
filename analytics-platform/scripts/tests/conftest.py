"""A small, made-up repository for the registry tests, and a simulated GitHub.

The domain and task names are invented, so that nothing here counts as a reference to a real
domain or task folder.
"""

import json
import subprocess
from collections.abc import Callable, Sequence
from urllib.parse import parse_qs, urlsplit

import pytest
import templates

DOMAINS = """\
# Kept comment.
platform_owners:
  - "@platform"
domains:
  master:
    name: Master data
    description: Shared concepts.
    business_owners:
      - role: Data lead
        name: Data Person
        email: data@example.com
    code_owners:
      - "@master-owner"
    reserved: true
  alpha:
    name: Alpha
    description: The first domain.  # kept too
    business_owners:
      - role: Alpha lead
        name: Alpha Person
        email: alpha@example.com
    code_owners:
      - "@alpha-owner"
"""

TASKS = """\
tasks:
  reports:
    track: ad_hoc
    domain_folders:
      - .
  apps:
    track: persistent
    domain_folders:
      - screens
  loads:
    track: persistent
    domain_folders: []
    source_folders:
      - feeds
"""


def _make_files(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a consistent snapshot, without code owners, plus any extra files."""
    files = {"domains/registry.yml": DOMAINS, "tasks/registry.yml": TASKS}
    for slug, name in (("master", "Master data"), ("alpha", "Alpha")):
        files |= templates.domain_documents(slug, name)
        for location in ("reports", "apps/screens"):
            folder = f"{location}/{slug}"
            files[f"{folder}/README.md"] = templates.domain_folder_readme(folder, slug, name)
    for slug in ("reports", "apps", "loads"):
        files[f"{slug}/README.md"] = f"# {slug}\n"
        files[f"tasks/{slug}/README.md"] = templates.task_document(slug, slug)
    return files | (extra or {})


@pytest.fixture
def make_files() -> Callable[..., dict[str, str]]:
    """Build a consistent snapshot, without code owners, plus any extra files."""
    return _make_files


@pytest.fixture
def snapshot() -> dict[str, str]:
    """A consistent snapshot of the made-up repository."""
    return _make_files()


class FakeGitHub:
    """Stands in for ``gh``: keeps issues, comments, labels and links between commands.

    Every command of ``briefs.py`` and ``plans.py`` reads and changes the same state, so a test can
    follow a request from its issue to its sub-issues. ``say`` and ``unlabel`` stand for people
    acting in GitHub web. Commands run as ``account``, who has a trusted role. A call it does not
    know fails the test, so a script cannot rely on something it does not simulate.

    ``changes`` records every command that changes an issue, ``old`` stands for a ``gh`` without
    sub-issues, and ``fail_at`` fails that issue creation once. ``pulls`` holds pull requests and
    ``runs`` workflow runs, as ``gh`` and the REST API give them; ``add_pull``, ``merge`` and
    ``add_run`` stand for people and GitHub Actions. A closed issue keeps why, as ``stateReason``.
    Comments are edited and deleted by their REST id with ``gh api``, and an issue lists the issues
    it blocks as ``blocking``.
    """

    def __init__(
        self, *issues: dict, old: bool = False, fail_at: int = 0, account: str = "alpha-owner"
    ) -> None:
        """Start with some issues, described as ``gh issue view`` gives them."""
        self.issues = {issue["number"]: issue for issue in issues}
        self.labels = {name for issue in issues for name in self.label_names(issue)}
        self.changes: list[list[str]] = []
        self.old, self.fail_at, self.created = old, fail_at, 0
        self.pulls: dict[int, dict] = {}
        self.runs: list[dict] = []
        self.account = account
        self.clock = 0

    def __call__(self, args: Sequence[str], body: str | None) -> str:
        """Answer one command."""
        words = list(args)
        if words[:2] == ["issue", "create"] and "--help" in words:
            return "--title string\n" + ("" if self.old else "--parent number\n")
        if words[:2] == ["issue", "view"]:
            return json.dumps(self._view(self._issue(words[2])))
        if words[:2] == ["issue", "list"]:
            return json.dumps(self._list(words))
        if words[:2] == ["pr", "view"]:
            if int(words[2]) not in self.pulls:
                raise subprocess.CalledProcessError(1, ["gh"], stderr=f"no pull request {words[2]}")
            return json.dumps(self.pulls[int(words[2])])
        if words[:2] == ["pr", "list"]:
            state = self._value(words, "--state") if "--state" in words else "open"
            pulls = self.pulls.values()
            return json.dumps([p for p in pulls if state == "all" or p["state"] == state.upper()])
        if words[:3] == ["api", "repos/{owner}/{repo}/commits/HEAD", "--jq"]:
            return "head\n"
        if words[0] == "api" and len(words) == 2:
            return json.dumps(self._api(words[1]))
        if words[:2] == ["api", "--method"] and words[2] in ("PATCH", "DELETE"):
            self.changes.append(words)
            return self._change_comment(words[2], words[3], body)
        if words[:2] == ["label", "create"]:
            self.labels.add(words[2])
            return ""
        if words[0] != "issue" or words[1] not in ("create", "edit", "close", "comment"):
            raise AssertionError(f"the simulated GitHub does not know: gh {' '.join(words)}")
        self.changes.append(words)
        if words[:2] == ["issue", "create"]:
            return self._create(words, body)
        issue = self._issue(words[2])
        if words[:2] == ["issue", "edit"]:
            self._edit(issue, words, body)
        elif words[:2] == ["issue", "close"]:
            issue["state"] = "CLOSED"
            reason = self._value(words, "--reason") if "--reason" in words else "completed"
            issue["stateReason"] = reason.upper().replace(" ", "_")
            if "--comment" in words:
                self._add_comment(issue, self._value(words, "--comment"), self.account, "OWNER")
        else:
            text = body if "--body-file" in words else self._value(words, "--body")
            return self._add_comment(issue, text or "", self.account, "OWNER") + "\n"
        return ""

    def say(
        self,
        number: int,
        body: str,
        author: str = "requester",
        association: str = "NONE",
        edited: bool = False,
    ) -> str:
        """Add a comment as someone in GitHub web would, and return its address."""
        return self._add_comment(self.issues[number], body, author, association, edited)

    def unlabel(self, number: int, label: str) -> None:
        """Remove a label as someone in GitHub web would."""
        issue = self.issues[number]
        issue["labels"] = [each for each in issue["labels"] if each["name"] != label]

    def add_pull(self, number: int, body: str, state: str = "OPEN", **fields: object) -> dict:
        """Open a pull request as someone would, and return it."""
        pull = {"number": number, "body": body, "state": state, "isDraft": False}
        pull |= {"mergeCommit": None, "mergedAt": None, "headRefOid": f"head{number}"}
        self.pulls[number] = pull | {"statusCheckRollup": []} | fields
        return self.pulls[number]

    def merge(self, number: int, sha: str) -> None:
        """Merge a pull request into a commit, as GitHub does once its checks and review pass."""
        self.clock += 1
        merged = {"oid": sha}, f"2026-12-23T10:{self.clock // 60:02d}:{self.clock % 60:02d}Z"
        self.pulls[number] |= {"state": "MERGED", "mergeCommit": merged[0], "mergedAt": merged[1]}

    def add_run(self, sha: str, steps: dict[str, str], **fields: object) -> dict:
        """Record a workflow run of the after-merge workflow for a push to main, unless changed."""
        number = 500 + len(self.runs)
        run = {"id": number, "path": ".github/workflows/work-merged.yml", "event": "push"}
        run |= {"head_branch": "main", "head_sha": sha, "status": "completed"}
        run |= {"html_url": f"https://github.com/o/r/actions/runs/{number}"}
        run |= {"updated_at": f"2026-12-23T11:00:{len(self.runs):02d}Z"}
        steps_ = [{"name": name, "conclusion": result} for name, result in steps.items()]
        self.runs.append(
            run
            | {"jobs": [{"steps": [{"name": "find", "conclusion": "success"}]}, {"steps": steps_}]}
            | fields
        )
        return self.runs[-1]

    def _api(self, path: str) -> object:
        """Answer the REST calls the work commands make."""
        address = urlsplit(path)
        parts = address.path.split("/")
        if parts[:3] != ["repos", "{owner}", "{repo}"]:
            raise AssertionError(f"the simulated GitHub does not know: gh api {path}")
        if parts[3] == "commits" and parts[5:] == ["pulls"]:
            return [
                {"number": p["number"], "body": p["body"], "merge_commit_sha": parts[4]}
                for p in self.pulls.values()
                if (p["mergeCommit"] or {}).get("oid") == parts[4]
            ]
        if parts[3:6] == ["actions", "workflows", "work-merged.yml"] and parts[6:] == ["runs"]:
            sha = parse_qs(address.query).get("head_sha", [""])[0]
            runs = [run for run in self.runs if run["head_sha"] == sha]
            return {"workflow_runs": [{k: v for k, v in r.items() if k != "jobs"} for r in runs]}
        if parts[3:5] == ["actions", "runs"] and len(parts) == 6:
            return {k: v for k, v in self._run(int(parts[5])).items() if k != "jobs"}
        if parts[3:5] == ["actions", "runs"] and parts[6:] == ["jobs"]:
            return {"jobs": self._run(int(parts[5]))["jobs"]}
        raise AssertionError(f"the simulated GitHub does not know: gh api {path}")

    def _run(self, number: int) -> dict:
        found = [run for run in self.runs if run["id"] == number]
        if not found:
            raise subprocess.CalledProcessError(1, ["gh"], stderr=f"no run {number}")
        return found[0]

    def sub_issues(self, parent: int) -> dict[int, dict]:
        """The sub-issues of a request, open or closed."""
        return {n: item for n, item in self.issues.items() if item.get("parent") == parent}

    @staticmethod
    def label_names(item: dict) -> list[str]:
        """The names of an issue's labels."""
        return [label["name"] for label in item.get("labels", ())]

    @staticmethod
    def _value(words: list[str], flag: str) -> str:
        return words[words.index(flag) + 1]

    def _issue(self, number: str) -> dict:
        if int(number) not in self.issues:
            raise subprocess.CalledProcessError(1, ["gh"], stderr=f"no issue #{number}")
        return self.issues[int(number)]

    def _list(self, words: list[str]) -> list[dict]:
        state = self._value(words, "--state") if "--state" in words else "open"
        label = self._value(words, "--label") if "--label" in words else None
        return [
            self._view(item)
            for item in self.issues.values()
            if (label is None or label in self.label_names(item))
            and (state == "all" or item["state"] == state.upper())
        ]

    def _view(self, item: dict) -> dict:
        blocked = {"nodes": [{"number": n} for n in item.get("blocked", ())]}
        blocking = [
            n for n, other in self.issues.items() if item["number"] in other.get("blocked", ())
        ]
        parent = {"number": item["parent"]} if item.get("parent") else None
        return item | {
            "url": f"https://github.com/o/r/issues/{item['number']}",
            "blockedBy": blocked,
            "blocking": {"nodes": [{"number": n} for n in blocking]},
            "parent": parent,
        }

    def _change_comment(self, method: str, path: str, body: str | None) -> str:
        """Edit or delete a comment by its REST id, as ``gh api`` does."""
        parts = path.split("/")
        if parts[:5] != ["repos", "{owner}", "{repo}", "issues", "comments"] or len(parts) != 6:
            raise AssertionError(f"the simulated GitHub does not know: gh api {path}")
        suffix = f"#issuecomment-{parts[5]}"
        for issue in self.issues.values():
            for at, comment in enumerate(issue.get("comments", ())):
                if comment["url"].endswith(suffix):
                    if method == "DELETE":
                        del issue["comments"][at]
                        return ""
                    comment |= {"body": json.loads(body or "{}")["body"]}
                    comment |= {"includesCreatedEdit": True}
                    return json.dumps(comment)
        raise subprocess.CalledProcessError(1, ["gh"], stderr=f"no comment {parts[5]}")

    def _labels_from(self, words: list[str], flag: str) -> list[str]:
        names = [
            name
            for at, word in enumerate(words)
            if word == flag
            for name in words[at + 1].split(",")
        ]
        if missing := [name for name in names if name not in self.labels]:
            raise subprocess.CalledProcessError(1, ["gh"], stderr=f"no label {missing[0]}")
        return names

    def _create(self, words: list[str], body: str | None) -> str:
        self.created += 1
        if self.created == self.fail_at:
            self.fail_at = 0
            raise subprocess.CalledProcessError(1, ["gh"], stderr="GitHub is down")
        number = max(self.issues, default=0) + 1
        blocked = self._value(words, "--blocked-by").split(",") if "--blocked-by" in words else []
        self.issues[number] = {
            "number": number,
            "title": self._value(words, "--title"),
            "body": body,
            "state": "OPEN",
            "labels": [{"name": name} for name in self._labels_from(words, "--label")],
            "comments": [],
            "parent": int(self._value(words, "--parent")) if "--parent" in words else None,
            "blocked": [int(n) for n in blocked],
        }
        return f"https://github.com/o/r/issues/{number}\n"

    def _edit(self, issue: dict, words: list[str], body: str | None) -> None:
        if "--title" in words:
            issue["title"] = self._value(words, "--title")
        if "--body-file" in words:
            issue["body"] = body
        if "--parent" in words:
            issue["parent"] = int(self._value(words, "--parent"))
        added = self._labels_from(words, "--add-label")
        removed = [
            name
            for at, word in enumerate(words)
            if word == "--remove-label"
            for name in words[at + 1].split(",")
        ]
        names = [name for name in self.label_names(issue) if name not in removed]
        issue["labels"] = [{"name": name} for name in dict.fromkeys([*names, *added])]
        for flag, sign in (("--add-blocked-by", 1), ("--remove-blocked-by", -1)):
            if flag in words:
                numbers = {int(n) for n in self._value(words, flag).split(",")}
                have = set(issue.get("blocked", ()))
                issue["blocked"] = sorted(have | numbers if sign > 0 else have - numbers)

    def _add_comment(
        self, issue: dict, body: str, author: str, association: str, edited: bool = False
    ) -> str:
        self.clock += 1
        url = f"https://github.com/o/r/issues/{issue['number']}#issuecomment-{self.clock}"
        hours, rest = divmod(self.clock, 3600)
        issue.setdefault("comments", []).append(
            {
                "authorAssociation": association,
                "author": {"login": author},
                "body": body,
                "url": url,
                "createdAt": f"2026-12-23T{hours:02d}:{rest // 60:02d}:{rest % 60:02d}Z",
                "includesCreatedEdit": edited,
            }
        )
        return url


@pytest.fixture
def fake_github() -> type[FakeGitHub]:
    """The simulated GitHub, to start with some issues."""
    return FakeGitHub
