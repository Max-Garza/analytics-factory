"""Tests for planning onboarding and deletion, without touching disk."""

from collections.abc import Callable

import operations
import pytest
from brief_format import BUSINESS_AREAS, FORMAT_REFERENCE
from codeowners import CODEOWNERS
from plan_format import PLAN_REFERENCE
from registry import BusinessOwner
from ruamel.yaml import YAML

BETA = {
    "name": "Beta",
    "description": "The second domain.",
    "business_owners": [BusinessOwner("Beta lead", "Beta Person", "beta@example.com")],
    "code_owners": ["@beta-owner"],
}


def apply(files: dict[str, str], plan: operations.Plan) -> dict[str, str]:
    """Return the snapshot as it would be after the plan."""
    prefixes = tuple(f"{folder}/" for folder in plan.removes)
    kept = {path: text for path, text in files.items() if not path.startswith(prefixes)}
    return {**kept, **plan.writes}


def refusal(call: Callable[[], object]) -> str:
    """Run an operation that must be refused and return the reasons."""
    with pytest.raises(operations.RefusedError) as caught:
        call()
    return str(caught.value)


@pytest.fixture
def synced(snapshot: dict[str, str]) -> dict[str, str]:
    """A snapshot that passes validation."""
    return apply(snapshot, operations.plan_sync(snapshot))


def test_sync_creates_missing_folders_and_code_owners(snapshot: dict[str, str]) -> None:
    """After syncing there is nothing left to report or to do."""
    del snapshot["reports/alpha/README.md"]

    result = apply(snapshot, operations.plan_sync(snapshot))

    assert operations.validate(result) == []
    assert operations.plan_sync(result) == operations.Plan({}, ())


def test_validate_reports_stale_code_owners(synced: dict[str, str]) -> None:
    """A hand edit is caught, and the message says how to fix it."""
    synced[CODEOWNERS] += "* @someone\n"

    [problem] = operations.validate(synced)

    assert "manage.py codeowners" in problem
    assert operations.validate(apply(synced, operations.plan_codeowners(synced))) == []


@pytest.mark.parametrize("path", [BUSINESS_AREAS, FORMAT_REFERENCE, PLAN_REFERENCE])
def test_validate_reports_missing_skill_references(path: str, synced: dict[str, str]) -> None:
    """The request skills cannot work without them."""
    del synced[path]

    [problem] = operations.validate(synced)

    assert problem.startswith(path)
    assert "manage.py sync" in problem


def test_validate_reports_a_hand_edited_plan_format(synced: dict[str, str]) -> None:
    """The planner would write fields that the scripts reject."""
    synced[PLAN_REFERENCE] += "| `mood` |  | How it feels. |\n"

    [problem] = operations.validate(synced)

    assert problem.startswith(PLAN_REFERENCE)
    assert operations.validate(apply(synced, operations.plan_sync(synced))) == []


def test_validate_reports_a_stale_business_area(synced: dict[str, str]) -> None:
    """Editing the registry by hand leaves the skill behind until the next sync."""
    registry = synced["domains/registry.yml"]
    synced["domains/registry.yml"] = registry.replace("The first domain.", "Something new.")

    [problem] = operations.validate(synced)

    assert problem.startswith(BUSINESS_AREAS)
    synced = apply(synced, operations.plan_sync(synced))
    assert operations.validate(synced) == []
    assert "Something new." in synced[BUSINESS_AREAS]


def test_removal_lines_gather_only_what_can_be_rebuilt() -> None:
    """Untracked files are named one by one unless a tool put them there."""
    found = {
        "apps/__pycache__/a.pyc": False,
        "apps/node_modules/x/index.js": False,
        "apps/node_modules/x/node_modules/y/index.js": False,
        "apps/node_modules/patched.js": True,
        "apps/node_modules.md": False,
        "apps/notes.local": False,
        "apps/page.sql": True,
    }

    assert operations.removal_lines(found) == [
        "apps/__pycache__/  (1 file(s) that can be installed or built again)",
        "apps/node_modules/  (2 file(s) that can be installed or built again)",
        "apps/node_modules/patched.js",
        "apps/node_modules.md  (cannot be restored from git)",
        "apps/notes.local  (cannot be restored from git)",
        "apps/page.sql",
    ]
    assert operations.removal_lines({}) == []


@pytest.mark.parametrize("plan", [operations.plan_sync, operations.plan_codeowners])
def test_bad_ownership_file_stops_changes(plan: Callable, synced: dict[str, str]) -> None:
    """A dependency that cannot be read must not be silently dropped."""
    synced["reports/master/ownership.yml"] = "secondry_domains: [alpha]"

    assert "unknown field" in refusal(lambda: plan(synced))
    assert "unknown field" in refusal(lambda: operations.plan_delete_domain(synced, "alpha"))


def test_onboarded_domain_is_complete_and_comments_survive(synced: dict[str, str]) -> None:
    """The result passes validation with no further edits."""
    result = apply(synced, operations.plan_onboard_domain(synced, "beta", **BETA))

    assert operations.validate(result) == []
    assert "reports/beta/README.md" in result
    assert "apps/screens/beta/README.md" in result
    assert "(`beta`): The second domain." in result[BUSINESS_AREAS]
    registry = result["domains/registry.yml"]
    assert "# Kept comment." in registry
    assert "# kept too" in registry
    assert '"@beta-owner"' in registry


def test_long_description_wraps_without_trailing_spaces(synced: dict[str, str]) -> None:
    """The linter rejects the trailing space that wrapping would otherwise leave."""
    details = {**BETA, "description": " ".join(["billing"] * 30)}

    registry = operations.plan_onboard_domain(synced, "beta", **details).writes[
        "domains/registry.yml"
    ]

    assert not [line for line in registry.splitlines() if line != line.rstrip()]
    assert (
        YAML(typ="safe").load(registry)["domains"]["beta"]["description"] == details["description"]
    )


def test_deleting_an_onboarded_domain_restores_the_repository(synced: dict[str, str]) -> None:
    """Onboarding then deleting leaves every file as it was."""
    added = apply(synced, operations.plan_onboard_domain(synced, "beta", **BETA))

    assert apply(added, operations.plan_delete_domain(added, "beta")) == synced


@pytest.mark.parametrize(
    ("slug", "changes", "occupied", "expected"),
    [
        ("alpha", {}, (), "already in domains/registry.yml"),
        ("Beta", {}, (), "lowercase words"),
        ("beta", {}, ("reports/beta",), "reports/beta/ already has content"),
        ("beta", {"description": " "}, (), "'description' is required"),
        ("beta", {"code_owners": ["beta"]}, (), "not a GitHub handle"),
        ("beta", {"business_owners": []}, (), "non-empty list"),
        (
            "beta",
            {"business_owners": [BusinessOwner("Lead", "Beta Person", "beta")]},
            (),
            "'beta' is not an email address",
        ),
    ],
)
def test_refused_domain_onboarding(
    slug: str, changes: dict, occupied: tuple, expected: str, synced: dict[str, str]
) -> None:
    """Taken names, occupied folders and incomplete details are all refused."""
    details = {**BETA, **changes, "occupied": occupied}

    assert expected in refusal(lambda: operations.plan_onboard_domain(synced, slug, **details))


@pytest.mark.parametrize("folders", [["."], ["inner/deep"], []])
def test_onboarded_task_is_complete(folders: list[str], synced: dict[str, str]) -> None:
    """A task with or without domain folders passes validation."""
    plan = operations.plan_onboard_task(
        synced, "exports", description="Files sent out.", track="ad_hoc", domain_folders=folders
    )
    result = apply(synced, plan)

    assert operations.validate(result) == []
    assert operations.parse_registry(result)[0].tasks["exports"].track == "ad_hoc"
    assert ("exports/README.md" in result) and ("tasks/exports/README.md" in result)
    assert apply(result, operations.plan_delete_task(result, "exports")) == synced


@pytest.mark.parametrize(
    ("slug", "description", "track", "folders", "exists", "expected"),
    [
        ("apps", "x", "ad_hoc", ["."], False, "already in tasks/registry.yml"),
        ("domains", "x", "ad_hoc", ["."], False, "platform folder"),
        ("exports", "x", "ad_hoc", ["."], True, "already exists"),
        ("exports", " ", "ad_hoc", ["."], False, "description is required"),
        ("exports", "x", "ad_hoc", ["../up"], False, "folder path inside the task"),
        ("exports", "x", "scheduled", ["."], False, "'scheduled' is not persistent or ad_hoc"),
    ],
)
def test_refused_task_onboarding(
    slug: str,
    description: str,
    track: str,
    folders: list[str],
    exists: bool,
    expected: str,
    synced: dict[str, str],
) -> None:
    """Taken names and unusable details are refused."""
    reason = refusal(
        lambda: operations.plan_onboard_task(
            synced,
            slug,
            description=description,
            track=track,
            domain_folders=folders,
            exists=exists,
        )
    )

    assert expected in reason


def test_delete_is_refused_for_a_declared_dependency(synced: dict[str, str]) -> None:
    """Work elsewhere that names the domain as secondary protects it."""
    synced["reports/master/shared/ownership.yml"] = "secondary_domains: [alpha]"

    reason = refusal(lambda: operations.plan_delete_domain(synced, "alpha"))

    assert "reports/master/shared/ownership.yml: declares 'alpha'" in reason


@pytest.mark.parametrize(
    "mention", ["domains/alpha", "../reports/alpha/query.sql", "apps/screens/alpha/"]
)
def test_delete_is_refused_for_a_path_reference(mention: str, synced: dict[str, str]) -> None:
    """The message names the file and line."""
    synced["loads/notes.md"] = f"# Notes\nSee {mention}\n"

    reason = refusal(lambda: operations.plan_delete_domain(synced, "alpha"))

    assert reason.startswith("loads/notes.md:2: refers to ")


def test_longer_names_and_the_targets_own_files_do_not_block(synced: dict[str, str]) -> None:
    """Look-alike paths and references from inside the domain are not dependencies."""
    synced["loads/notes.md"] = "domains/alphabet reports/alpha-two old-reports/alpha alpha\n"
    synced["reports/alpha/notes.md"] = "See domains/alpha\n"
    synced["reports/alpha/work/ownership.yml"] = "secondary_domains: [master]"

    plan = operations.plan_delete_domain(synced, "alpha")

    assert plan.removes == ("domains/alpha", "reports/alpha", "apps/screens/alpha")
    assert "@alpha-owner" not in plan.writes[CODEOWNERS]


@pytest.mark.parametrize(
    ("slug", "expected"), [("master", "reserved"), ("nobody", "not a registered domain")]
)
def test_refused_domain_deletion(slug: str, expected: str, synced: dict[str, str]) -> None:
    """The reserved domain and unknown names cannot be deleted."""
    assert expected in refusal(lambda: operations.plan_delete_domain(synced, slug))


@pytest.mark.parametrize("mention", ["[apps](apps/README.md)", "see tasks/apps for more"])
def test_task_delete_is_refused_while_referenced(mention: str, synced: dict[str, str]) -> None:
    """A link into the task or its documentation blocks deletion."""
    synced["README.md"] = mention

    assert "README.md:1" in refusal(lambda: operations.plan_delete_task(synced, "apps"))


def test_task_delete_ignores_longer_names(synced: dict[str, str]) -> None:
    """Another folder that merely ends with the task's name is not a reference."""
    synced["README.md"] = "web-apps/ tasks/apps-old apps"

    assert operations.plan_delete_task(synced, "apps").removes == ("apps", "tasks/apps")


def test_unknown_task_cannot_be_deleted(synced: dict[str, str]) -> None:
    """Deleting something unregistered is refused."""
    assert "not a registered task" in refusal(
        lambda: operations.plan_delete_task(synced, "nothing")
    )


# Built from parts: spelled out, it would be a reference that stops the demo being cleared.
MASTER_SOURCE = "/".join(("domains", "master", "sources", "hub.md"))


@pytest.fixture
def demo(synced: dict[str, str]) -> dict[str, str]:
    """A repository with the demo domain, another domain's work and work under master."""
    onboard = operations.plan_onboard_domain(synced, operations.DEMO_DOMAIN, **BETA)
    files = apply(synced, onboard)
    files["domains/master/README.md"] = "# Master data\n\nOur process.\n"
    files[MASTER_SOURCE] = "A source.\n"
    files["reports/master/calendar/query.sql"] = "select 1;\n"
    files["reports/hr/headcount/query.sql"] = "select 1;\n"
    return files


def test_clearing_the_demo_resets_master_and_keeps_the_rest(demo: dict[str, str]) -> None:
    """The result is valid, and master holds only what a new domain starts with."""
    plan = operations.plan_clear_demo(demo)
    result = apply(demo, plan)

    assert operations.validate(result) == []
    assert not [path for path in result if "hr" in path.split("/")]
    assert "reports/alpha/README.md" in result
    assert "(`hr`)" in demo[BUSINESS_AREAS]
    assert "(`hr`)" not in result[BUSINESS_AREAS]
    assert "data" in plan.removes
    assert sorted(path for path in result if "master" in path.split("/")) == [
        "apps/screens/master/README.md",
        "domains/master/README.md",
        "domains/master/architecture-decisions.md",
        "domains/master/process-decisions.md",
        "reports/master/README.md",
    ]
    assert "Our process." not in result["domains/master/README.md"]


def test_clearing_rewrites_unchanged_starting_files(demo: dict[str, str]) -> None:
    """Their folders are removed, so they must be written even though nothing changed."""
    plan = operations.plan_clear_demo(demo)

    assert "reports/master/README.md" in plan.writes
    assert "apps/screens/master/README.md" in plan.writes


@pytest.mark.parametrize(
    ("path", "text", "reason"),
    [
        ("reports/alpha/ownership.yml", "secondary_domains: [hr]", "declares 'hr'"),
        ("notes.md", "see reports/hr/headcount", "refers to reports/hr"),
        ("notes.md", f"see {MASTER_SOURCE}", f"refers to {MASTER_SOURCE}"),
        ("reports/alpha/q.sql", "-- reports/master/calendar", "refers to reports/master/calendar"),
    ],
)
def test_clearing_is_refused_while_something_kept_depends_on_it(
    demo: dict[str, str], path: str, text: str, reason: str
) -> None:
    """Declared owners and path references both count."""
    demo[path] = text

    assert reason in refusal(lambda: operations.plan_clear_demo(demo))


def test_references_to_what_master_keeps_do_not_block(demo: dict[str, str]) -> None:
    """A link to a starting document still works afterwards."""
    demo["notes.md"] = "domains/master/README.md and reports/master"

    assert operations.plan_clear_demo(demo).removes


def test_clearing_twice_is_refused(demo: dict[str, str]) -> None:
    """A second run must not wipe master work done since."""
    result = apply(demo, operations.plan_clear_demo(demo))

    assert "already cleared" in refusal(lambda: operations.plan_clear_demo(result))


@pytest.fixture
def shipped(snapshot: dict[str, str]) -> dict[str, str]:
    """The demo with its tasks, platform files that serve them and marked parts."""
    snapshot = {path: text for path, text in snapshot.items() if "alpha" not in path.split("/")}
    domains = snapshot["domains/registry.yml"]
    snapshot["domains/registry.yml"] = domains[: domains.index("  alpha:")]
    onboard = operations.plan_onboard_domain(snapshot, operations.DEMO_DOMAIN, **BETA)
    files = apply(snapshot, onboard)
    library = operations.TASK_LIBRARIES[0]
    files[f"{library}/pyproject.toml"] = '[project]\nname = "task-library"\n'
    files["apps/pyproject.toml"] = (
        '[project]\nname = "screen-apps"\ndependencies = ["task-library"]\n'
    )
    files["pyproject.toml"] = (
        '[project]\nname = "workspace"\n\n'
        f'[tool.uv.workspace]\nmembers = [\n    "{library}",\n    "apps",\n    "kept",\n]\n'
    )
    files["analytics-platform/kept/pyproject.toml"] = '[project]\nname = "kept"\n'
    files["uv.lock"] = f'source = {{ editable = "{library}" }}\n'
    files["README.md"] = (
        "| Folder | Work |\n|---|---|\n| [`apps/`](apps/README.md) | Apps |\n"
        "| [`domains/`](domains/registry.yml) | Domains |\n\n"
        "<!-- tasks:begin -->\nOpen apps/screens.\n\n<!-- tasks:end -->\nStays.\n"
    )
    return files


def test_clearing_tasks_leaves_an_empty_valid_base(shipped: dict[str, str]) -> None:
    """Tasks, what serves them and marked parts go; the rest of shared files stays."""
    result = apply(shipped, operations.plan_clear_demo_and_tasks(shipped))

    assert operations.validate(result) == []
    registry, _ = operations.parse_registry(result)
    assert not registry.tasks
    assert set(registry.domains) == {"master"}
    tops = {path.split("/")[0] for path in result}
    assert not tops & {"reports", "apps", "loads"}
    assert [path for path in result if path.startswith("tasks/")] == ["tasks/registry.yml"]
    assert "domains/master/README.md" in result
    assert result["README.md"] == (
        "| Folder | Work |\n|---|---|\n| [`domains/`](domains/registry.yml) | Domains |\n\nStays.\n"
    )
    project = result["pyproject.toml"]
    assert '"kept"' in project
    assert '"apps"' not in project
    assert operations.TASK_LIBRARIES[0] not in project


def test_tasks_can_be_added_after_clearing_them_all(shipped: dict[str, str]) -> None:
    """The first new entry is laid out like any other, not on one line."""
    files = apply(shipped, operations.plan_clear_demo_and_tasks(shipped))

    details = {"description": "New.", "track": "ad_hoc", "domain_folders": ["."], "exists": False}
    files = apply(files, operations.plan_onboard_task(files, "fresh", **details))

    assert operations.validate(files) == []
    assert (
        "tasks:\n  fresh:\n    track: ad_hoc\n    domain_folders:\n      - .\n"
        in files["tasks/registry.yml"]
    )


def test_clearing_tasks_includes_ones_someone_added(shipped: dict[str, str]) -> None:
    """All means all; the preview lists them."""
    details = {"description": "Own.", "track": "ad_hoc", "domain_folders": ["."], "exists": False}
    files = apply(shipped, operations.plan_onboard_task(shipped, "own-task", **details))

    assert "own-task" in operations.plan_clear_demo_and_tasks(files).removes


@pytest.mark.parametrize(
    ("path", "text", "reason"),
    [
        ("notes.md", "see apps/screens", "notes.md:1: refers to apps/"),
        ("notes.md", "see tasks/apps", "notes.md:1: refers to tasks/apps"),
        ("notes.md", operations.TASK_LIBRARIES[0], "notes.md:1: refers to "),
        ("notes.md", "# tasks:begin", "notes.md: line 1: tasks:begin is never ended"),
        (
            "analytics-platform/kept/pyproject.toml",
            '[project]\nname = "kept"\ndependencies = ["screen-apps"]\n',
            "depends on screen-apps",
        ),
    ],
)
def test_clearing_tasks_is_refused_while_something_kept_needs_them(
    shipped: dict[str, str], path: str, text: str, reason: str
) -> None:
    """An unmarked reference stops it and is named."""
    shipped[path] = text

    assert reason in refusal(lambda: operations.plan_clear_demo_and_tasks(shipped))


def test_clearing_tasks_is_refused_with_another_domain_or_twice(
    shipped: dict[str, str], demo: dict[str, str]
) -> None:
    """Either means the repository is in use."""
    assert "'alpha' is registered" in refusal(lambda: operations.plan_clear_demo_and_tasks(demo))

    cleared = apply(shipped, operations.plan_clear_demo(shipped))

    assert "already cleared" in refusal(lambda: operations.plan_clear_demo_and_tasks(cleared))


ROOT_PROJECT = """\
[project]
name = "workspace"
dependencies = []

# Kept comment.
[tool.uv.workspace]
members = [
    "libs/shared",
    "apps",
]

[tool.uv.sources]
shared = { workspace = true }
screen-apps = { workspace = true }

[dependency-groups]
dev = [
    "shared",
    "screen-apps",  # listed so that it is installed
    "pytest",
]
"""


@pytest.fixture
def workspace(synced: dict[str, str]) -> dict[str, str]:
    """A repository where the apps task has its own Python project."""
    synced["pyproject.toml"] = ROOT_PROJECT
    synced["apps/pyproject.toml"] = '[project]\nname = "Screen_Apps"\n'
    synced["libs/shared/pyproject.toml"] = '[project]\nname = "shared"\ndependencies = []\n'
    return synced


def test_deleting_a_workspace_task_removes_its_declarations(workspace: dict[str, str]) -> None:
    """Member, source and group entries go; comments and everything else stay."""
    project = operations.plan_delete_task(workspace, "apps").writes["pyproject.toml"]

    assert "screen-apps" not in project
    assert '"apps"' not in project
    assert "# Kept comment." in project
    for kept in ('"libs/shared",', "shared = { workspace = true }", '"shared",', '"pytest",'):
        assert kept in project


def test_deleting_a_task_without_a_project_leaves_the_workspace(
    workspace: dict[str, str],
) -> None:
    """There is nothing to remove for a task with no Python project."""
    plan = operations.plan_delete_task(workspace, "reports")

    assert "pyproject.toml" not in plan.writes


@pytest.mark.parametrize(
    ("path", "declaration"),
    [
        ("libs/shared/pyproject.toml", 'dependencies = ["screen.apps>=1"]'),
        ("libs/shared/pyproject.toml", 'optional-dependencies = { ui = ["screen-apps"] }'),
        ("pyproject.toml", 'dependencies = ["screen-apps"]'),
    ],
)
def test_task_delete_is_refused_while_its_package_is_depended_on(
    path: str, declaration: str, workspace: dict[str, str]
) -> None:
    """Removing the package would break the project that needs it."""
    workspace[path] = f'[project]\nname = "needs-it"\n{declaration}\n'

    reason = refusal(lambda: operations.plan_delete_task(workspace, "apps"))

    assert f"{path}: depends on screen-apps" in reason


def test_unreadable_project_file_stops_task_delete(workspace: dict[str, str]) -> None:
    """A dependency that cannot be read must not be silently dropped."""
    workspace["libs/shared/pyproject.toml"] = "[project\n"

    reason = refusal(lambda: operations.plan_delete_task(workspace, "apps"))

    assert "libs/shared/pyproject.toml: invalid TOML" in reason
