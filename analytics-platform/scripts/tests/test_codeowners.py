"""Tests for code owners generation."""

from collections.abc import Callable

import codeowners
import registry


def rules(files: dict[str, str]) -> list[str]:
    """Generate code owners for the made-up repository and return its rules."""
    parsed, _ = registry.parse_registry(files)
    declared, _ = registry.parse_ownership(files, parsed)
    text = codeowners.build_codeowners(parsed, declared)
    return [line for line in text.splitlines() if not line.startswith("#")]


def test_platform_owns_everything_outside_domain_folders(make_files: Callable[..., dict]) -> None:
    """The catch-all comes first, so every later rule overrides it."""
    assert rules(make_files()) == [
        "* @platform",
        "/apps/screens/alpha/ @alpha-owner",
        "/apps/screens/master/ @master-owner",
        "/domains/alpha/ @alpha-owner",
        "/domains/master/ @master-owner",
        "/reports/alpha/ @alpha-owner",
        "/reports/master/ @master-owner",
    ]


def test_shared_work_lists_both_owners_and_deeper_rules_come_last(
    make_files: Callable[..., dict],
) -> None:
    """A nested ownership file replaces its parent's secondaries."""
    lines = rules(
        make_files(
            {
                "reports/alpha/ownership.yml": "secondary_domains: [master]",
                "reports/alpha/my work/ownership.yml": "secondary_domains: []",
            }
        )
    )

    assert lines[-3:] == [
        "/reports/alpha/ @alpha-owner @master-owner",
        "/reports/alpha/my\\ work/ @alpha-owner",
        "/reports/master/ @master-owner",
    ]


def test_an_owner_of_both_domains_is_listed_once(make_files: Callable[..., dict]) -> None:
    """One maintainer for two domains appears once."""
    files = make_files({"reports/alpha/a/ownership.yml": "secondary_domains: [master]"})
    text = files["domains/registry.yml"].replace("@master-owner", "@alpha-owner")

    assert "/reports/alpha/a/ @alpha-owner" in rules({**files, "domains/registry.yml": text})
