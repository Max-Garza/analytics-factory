"""Tests for the branch protection script."""

import json
from collections.abc import Sequence

import protect_main
import pytest


class FakeGh:
    """Record ``gh`` calls and answer the ruleset listing."""

    def __init__(self, rulesets: list[dict]) -> None:
        """Start with the rulesets the repository already has."""
        self.rulesets = rulesets
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, args: Sequence[str], body: str | None = None) -> str:
        """Record one call."""
        self.calls.append((list(args), body))
        return json.dumps(self.rulesets) if body is None else "{}"


def rules_by_type(ruleset: dict) -> dict[str, dict]:
    """Index a ruleset's rules by type."""
    return {rule["type"]: rule.get("parameters", {}) for rule in ruleset["rules"]}


@pytest.mark.parametrize("approvals", [0, 1, 2])
def test_ruleset_protects_main(approvals: int) -> None:
    """Every protection is present and nobody can bypass it."""
    ruleset = protect_main.build_ruleset(approvals)
    rules = rules_by_type(ruleset)

    assert ruleset["enforcement"] == "active"
    assert ruleset["bypass_actors"] == []
    assert ruleset["conditions"]["ref_name"]["include"] == ["refs/heads/main"]
    assert {"deletion", "non_fast_forward"} <= rules.keys()
    assert rules["pull_request"]["required_approving_review_count"] == approvals
    assert rules["required_status_checks"]["required_status_checks"] == [
        {"context": "check"},
        {"context": "work"},
    ]


def test_creates_the_ruleset_when_absent() -> None:
    """An unrelated ruleset is left alone."""
    gh = FakeGh([{"id": 1, "name": "other"}])

    assert protect_main.protect_main("owner/repo", 1, gh) == "created"
    args, body = gh.calls[-1]
    assert args[1:4] == ["--method", "POST", "repos/owner/repo/rulesets"]
    assert json.loads(body) == protect_main.build_ruleset(1)


def test_updates_the_ruleset_when_present() -> None:
    """Running again changes the existing ruleset instead of adding another."""
    gh = FakeGh([{"id": 7, "name": protect_main.RULESET_NAME}])

    assert protect_main.protect_main("owner/repo", 0, gh) == "updated"
    args, body = gh.calls[-1]
    assert args[1:4] == ["--method", "PUT", "repos/owner/repo/rulesets/7"]
    assert json.loads(body) == protect_main.build_ruleset(0)


def test_approvals_default_to_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """One approving review is required unless the caller says otherwise."""
    seen = []
    monkeypatch.setattr(
        protect_main, "protect_main", lambda repo, approvals: seen.append(approvals)
    )

    assert protect_main.main(["--repo", "owner/repo"]) == 0
    assert seen == [1]


def test_rejects_negative_approvals() -> None:
    """A negative count is a usage error."""
    with pytest.raises(SystemExit):
        protect_main.main(["--repo", "owner/repo", "--approvals", "-1"])
