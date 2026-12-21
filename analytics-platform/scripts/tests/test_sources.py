"""Tests for folders organized by source, which declare their owner instead of inheriting it."""

from collections.abc import Callable

import operations
import pytest
import registry
from codeowners import CODEOWNERS
from registry import BusinessOwner

FEED = "loads/feeds/ledger/ownership.yml"
OWNED = "primary_domain: alpha\n"


def apply(files: dict[str, str], plan: operations.Plan) -> dict[str, str]:
    """Return the snapshot as it would be after the plan."""
    prefixes = tuple(f"{folder}/" for folder in plan.removes)
    kept = {path: text for path, text in files.items() if not path.startswith(prefixes)}
    return {**kept, **plan.writes}


@pytest.fixture
def synced(make_files: Callable[..., dict]) -> dict[str, str]:
    """A valid repository with one source folder owned by ``alpha``."""
    files = make_files({FEED: OWNED, "loads/feeds/ledger/feed.sql": "select 1;\n"})
    return apply(files, operations.plan_sync(files))


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        ("source_folders:\n      - ../up", "is not '.' or a folder path"),
        ("source_folders: feeds", "'source_folders' must be a list"),
        ("source_folders:\n      - feeds\n      - feeds/inner", "repeats or overlaps"),
    ],
)
def test_bad_source_folders(new: str, expected: str, make_files: Callable[..., dict]) -> None:
    """Source folders must be distinct paths inside the task."""
    files = make_files()
    files["tasks/registry.yml"] = files["tasks/registry.yml"].replace(
        "source_folders:\n      - feeds", new
    )

    _, problems = registry.parse_registry(files)

    assert any(expected in problem for problem in problems)


def test_a_location_cannot_be_both_domain_and_source(make_files: Callable[..., dict]) -> None:
    """One path cannot be organized two ways."""
    files = make_files()
    files["tasks/registry.yml"] = files["tasks/registry.yml"].replace(
        "      - screens\n", "      - screens\n    source_folders:\n      - screens/inner\n"
    )

    _, problems = registry.parse_registry(files)

    assert any("source folder 'screens/inner' repeats or overlaps" in item for item in problems)


def test_declared_owners_are_listed(synced: dict[str, str]) -> None:
    """A source folder and work beneath it list the owners of their declared domains."""
    synced["loads/feeds/ledger/deep/ownership.yml"] = "secondary_domains: [master]"
    result = apply(synced, operations.plan_codeowners(synced))

    assert operations.validate(result) == []
    assert "/loads/feeds/ledger/ @alpha-owner\n" in result[CODEOWNERS]
    assert "/loads/feeds/ledger/deep/ @alpha-owner @master-owner\n" in result[CODEOWNERS]


@pytest.mark.parametrize(
    ("path", "content", "expected"),
    [
        (FEED, None, "loads/feeds/ledger/: needs an ownership.yml"),
        (FEED, "secondary_domains: [alpha]", "'primary_domain' must name"),
        (FEED, "primary_domain: nobody", "'primary_domain' must name"),
        (FEED, "primary_domain: [alpha]", "'primary_domain' must name"),
        (FEED, OWNED + "secondary_domains: [alpha]", "already the primary"),
        (FEED, OWNED + "secondary_domains: master", "must be a list"),
        (FEED, OWNED + "owner: x", "unknown field"),
        ("loads/feeds/ledger/a/ownership.yml", OWNED, "already decided"),
        ("reports/alpha/a/ownership.yml", "primary_domain: master", "already decided"),
        ("loads/feeds/ownership.yml", OWNED, "not inside a domain folder or source folder"),
    ],
)
def test_bad_source_ownership(
    path: str, content: str | None, expected: str, synced: dict[str, str]
) -> None:
    """Every source folder needs one valid primary domain, and nothing else may state one."""
    if content is None:
        del synced[path]
    else:
        synced[path] = content

    assert any(expected in problem for problem in operations.validate(synced))


def test_delete_is_refused_while_a_source_folder_is_owned(synced: dict[str, str]) -> None:
    """The message names the declaring file."""
    with pytest.raises(operations.RefusedError) as caught:
        operations.plan_delete_domain(synced, "alpha")

    assert f"{FEED}: declares 'alpha' as its primary domain" in str(caught.value)


@pytest.fixture
def demo(synced: dict[str, str]) -> dict[str, str]:
    """Source folders owned by the demo domain, by ``master`` and by another domain."""
    onboard = operations.plan_onboard_domain(
        synced,
        operations.DEMO_DOMAIN,
        name="Demo",
        description="The demo.",
        business_owners=[BusinessOwner("Lead", "Demo Person", "demo@example.com")],
        code_owners=["@demo-owner"],
    )
    files = apply(synced, onboard)
    files["loads/feeds/people/ownership.yml"] = "primary_domain: hr\n"
    files["loads/feeds/places/ownership.yml"] = "primary_domain: master\nsecondary_domains: [hr]\n"
    return files


def test_clearing_removes_demo_and_master_sources(demo: dict[str, str]) -> None:
    """Another domain's source folder survives."""
    plan = operations.plan_clear_demo(demo)
    result = apply(demo, plan)

    assert operations.validate(result) == []
    assert {"loads/feeds/people", "loads/feeds/places"} <= set(plan.removes)
    assert "loads/feeds/ledger/feed.sql" in result


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        (FEED, OWNED + "secondary_domains: [hr]", f"{FEED}: declares 'hr'"),
        ("notes.md", "see loads/feeds/people", "refers to loads/feeds/people"),
    ],
)
def test_clearing_is_refused_while_a_kept_source_depends_on_the_demo(
    demo: dict[str, str], path: str, text: str, expected: str
) -> None:
    """Declarations and references both block."""
    demo[path] = text

    with pytest.raises(operations.RefusedError) as caught:
        operations.plan_clear_demo(demo)

    assert expected in str(caught.value)
