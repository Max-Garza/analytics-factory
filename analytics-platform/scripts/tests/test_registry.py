"""Tests for registry parsing and structure checks."""

from collections.abc import Callable

import pytest
import registry

GOOD_OWNERSHIP = "secondary_domains:\n  - master\n"


def problems_for(files: dict[str, str]) -> list[str]:
    """Run every check in this module."""
    parsed, problems = registry.parse_registry(files)
    _, ownership = registry.parse_ownership(files, parsed)
    return problems + ownership + registry.check_structure(files, parsed)


def test_consistent_repository_has_no_problems(snapshot: dict[str, str]) -> None:
    """The fixture, with a valid ownership file, is clean."""
    snapshot["reports/alpha/work/ownership.yml"] = GOOD_OWNERSHIP

    assert problems_for(snapshot) == []


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("    name: Alpha\n", "", "alpha: 'name' is required"),
        ("The first domain.", '""', "alpha: 'description' is required"),
        ('"@alpha-owner"', "alpha-owner", "'alpha-owner' in 'code_owners' is not a GitHub"),
        ("  alpha:", "  Alpha_One:", "Alpha_One: identifier must be lowercase"),
        ("    reserved: true\n", "", "'master' must have 'reserved: true'"),
        ("  master:", "  other:", "the 'master' domain is missing"),
        ('  - "@platform"', "  []", "'platform_owners' must be a non-empty list"),
        ("    name: Alpha\n", "    nmae: Alpha\n", "unknown field 'nmae'"),
    ],
)
def test_bad_domain_entry(
    old: str, new: str, expected: str, make_files: Callable[..., dict]
) -> None:
    """Each problem names the entry and what is wrong."""
    files = make_files()
    files["domains/registry.yml"] = files["domains/registry.yml"].replace(old, new)

    assert any(expected in problem for problem in problems_for(files))


ALPHA_OWNER = """\
      - role: Alpha lead
        name: Alpha Person
        email: alpha@example.com
"""


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (ALPHA_OWNER, "      []\n", "'business_owners' must be a non-empty list"),
        (ALPHA_OWNER, "      - Alpha lead\n", "1 must have a role, name and email"),
        ("- role: Alpha lead\n        name:", "- name:", "1: 'role' is required"),
        ("        name: Alpha Person\n", "", "1: 'name' is required"),
        ("        email: alpha@example.com\n", "", "1: 'email' is required"),
        ("Alpha Person", '" "', "1: 'name' is required"),
        ("alpha@example.com\n", "alpha@example.com\n        phone: 1\n", "unknown field 'phone'"),
        ("alpha@example.com", "alpha.example.com", "'alpha.example.com' is not an email"),
        ("alpha@example.com", "alpha@example", "'alpha@example' is not an email"),
        ("alpha@example.com", "Al <alpha@example.com>", "is not an email"),
    ],
)
def test_bad_business_owner(
    old: str, new: str, expected: str, make_files: Callable[..., dict]
) -> None:
    """Each problem names the domain and what is wrong."""
    files = make_files()
    assert old in files["domains/registry.yml"]
    files["domains/registry.yml"] = files["domains/registry.yml"].replace(old, new)

    _, problems = registry.parse_registry(files)

    assert any("alpha: " in problem and expected in problem for problem in problems)


def test_domain_can_have_several_business_owners(make_files: Callable[..., dict]) -> None:
    """Each owner is kept, in order."""
    files = make_files()
    second = ALPHA_OWNER.replace("Alpha", "Deputy").replace("alpha@", "deputy@")
    files["domains/registry.yml"] = files["domains/registry.yml"].replace(
        ALPHA_OWNER, ALPHA_OWNER + second
    )

    parsed, problems = registry.parse_registry(files)

    assert problems == []
    assert [owner.email for owner in parsed.domains["alpha"].business_owners] == [
        "alpha@example.com",
        "deputy@example.com",
    ]


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        ("      - ../up", "is not '.' or a folder path"),
        ("      - .\n      - screens", "repeats or overlaps"),
        ("      - screens\n      - screens/inner", "repeats or overlaps"),
    ],
)
def test_bad_domain_folders(new: str, expected: str, make_files: Callable[..., dict]) -> None:
    """Domain folders must be distinct paths inside the task."""
    files = make_files()
    files["tasks/registry.yml"] = files["tasks/registry.yml"].replace("      - screens", new)

    assert any(expected in problem for problem in problems_for(files))


@pytest.mark.parametrize("content", ["", "[]", "domains: [", "domains: {}\n"])
def test_empty_or_broken_registries_are_reported(content: str) -> None:
    """No input crashes the parser."""
    _, problems = registry.parse_registry(
        {"domains/registry.yml": content, "tasks/registry.yml": content}
    )

    assert problems


def test_missing_registries_are_reported() -> None:
    """An empty repository is a problem, not an error."""
    _, problems = registry.parse_registry({})

    assert "domains/registry.yml: file is missing" in problems
    assert "tasks/registry.yml: file is missing" in problems


@pytest.mark.parametrize(
    ("path", "content", "expected"),
    [
        ("reports/alpha/a/ownership.yml", "secondary_domains: [nobody]", "unknown domain"),
        ("reports/alpha/a/ownership.yml", "secondary_domains: [alpha]", "already the primary"),
        ("reports/alpha/a/ownership.yml", "secondary_domains: [master, master]", "listed twice"),
        ("reports/alpha/a/ownership.yml", "secondry_domains: [master]", "unknown field"),
        ("reports/alpha/a/ownership.yml", "{}", "must be a list"),
        ("reports/alpha/a/ownership.yml", "secondary_domains: [", "invalid YAML"),
        ("loads/ownership.yml", GOOD_OWNERSHIP, "not inside a domain folder"),
        ("domains/alpha/ownership.yml", GOOD_OWNERSHIP, "not inside a domain folder"),
        ("reports/ownership.yml", GOOD_OWNERSHIP, "not inside a domain folder"),
    ],
)
def test_bad_ownership_file(
    path: str, content: str, expected: str, make_files: Callable[..., dict]
) -> None:
    """Each problem names the file and what is wrong."""
    problems = problems_for(make_files({path: content}))

    assert any(problem.startswith(path) and expected in problem for problem in problems)


@pytest.mark.parametrize(
    ("removed", "added", "expected"),
    [
        ("domains/alpha/process-decisions.md", None, "missing document for domain 'alpha'"),
        ("tasks/apps/README.md", None, "missing for task 'apps'"),
        ("loads/README.md", None, "missing for task 'loads'"),
        ("apps/screens/alpha/README.md", None, "apps/screens/alpha/: missing domain folder"),
        (None, "reports/beta/x.sql", "reports/beta/: not a registered domain"),
        (None, "extras/x.py", "extras/: not a registered task"),
        (None, "domains/beta/README.md", "domains/beta/: has no registry entry"),
        (None, "tasks/beta/README.md", "tasks/beta/: has no registry entry"),
    ],
)
def test_structure_problems(
    removed: str | None, added: str | None, expected: str, make_files: Callable[..., dict]
) -> None:
    """Folders and documents must match the registries."""
    files = make_files({added: ""} if added else None)
    files.pop(removed, None)

    assert any(expected in problem for problem in problems_for(files))


def test_reports_every_problem_at_once(make_files: Callable[..., dict]) -> None:
    """One failure does not hide another."""
    files = make_files({"extras/x.py": "", "reports/beta/x.sql": ""})

    assert len(problems_for(files)) == 2


def test_files_beside_domain_folders_and_hidden_folders_are_allowed(
    make_files: Callable[..., dict],
) -> None:
    """Task-wide files and tool folders are not unknown domains or tasks."""
    files = make_files({"apps/screens/shared.py": "", ".github/x.yml": "", "apps/common/y.py": ""})

    assert problems_for(files) == []


@pytest.mark.parametrize("track", ["persistent", "ad_hoc"])
def test_each_track_is_read(track: str, make_files: Callable[..., dict]) -> None:
    """Both tracks are valid and kept on the task."""
    files = make_files()
    files["tasks/registry.yml"] = files["tasks/registry.yml"].replace(
        "  apps:\n    track: persistent", f"  apps:\n    track: {track}"
    )

    parsed, problems = registry.parse_registry(files)

    assert problems == []
    assert parsed.tasks["apps"].track == track


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        ("", "tasks/registry.yml: apps: 'track' is required: persistent or ad_hoc"),
        ("    track: scheduled\n", "apps: track 'scheduled' is not persistent or ad_hoc"),
        ("    track:\n", "apps: track 'None' is not persistent or ad_hoc"),
    ],
)
def test_missing_or_unknown_track(new: str, expected: str, make_files: Callable[..., dict]) -> None:
    """The problem names the task and the two allowed values."""
    files = make_files()
    files["tasks/registry.yml"] = files["tasks/registry.yml"].replace(
        "    track: persistent\n    domain_folders:\n      - screens",
        f"{new}    domain_folders:\n      - screens",
    )

    _, problems = registry.parse_registry(files)

    assert any(expected in problem for problem in problems)
