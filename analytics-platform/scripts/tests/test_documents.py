"""Tests for listing source documents, detecting changes and clearing the demo's."""

import subprocess
from collections.abc import Callable
from pathlib import Path

import documents
import operations
import pytest
import registry
from documents import Change
from registry import BusinessOwner

MARK = "a" * 40
# Built from parts: spelled out, it would be a reference that stops the demo being cleared.
MASTER_DOCUMENT = "/".join(("domains", "master", "README.md"))
DEMO_OWNER = "/".join(("domains", "hr"))
MASTER_OWNER = "/".join(("domains", "master"))


def apply(files: dict[str, str], plan: operations.Plan) -> dict[str, str]:
    """Return the snapshot as it would be after the plan."""
    kept = {
        path: text for path, text in files.items() if not documents.is_under(path, plan.removes)
    }
    return {**kept, **plan.writes}


def listing(files: dict[str, str], path: str, slug: str, value: str) -> None:
    """Give one registry entry a ``source_documents`` value, written as YAML."""
    head, _, tail = files[path].partition(f"  {slug}:\n")
    files[path] = f"{head}  {slug}:\n    source_documents: {value}\n{tail}"


@pytest.fixture
def synced(make_files: Callable[..., dict]) -> dict[str, str]:
    """A valid repository holding two documents."""
    files = make_files({"loads/manuals/leave.md": "Leave.\n", "loads/manuals/sql.md": "SQL.\n"})
    return apply(files, operations.plan_sync(files))


def test_entries_without_a_list_stay_valid(synced: dict[str, str]) -> None:
    """The field is optional."""
    synced = {path: text for path, text in synced.items() if not path.startswith("loads/manuals/")}

    parsed, problems = registry.parse_registry(synced)

    assert problems == []
    assert all(owned == () for owned in documents.listings(parsed).values())


@pytest.mark.parametrize("path", ["domains/registry.yml", "tasks/registry.yml"])
def test_files_and_folders_can_be_listed(path: str, make_files: Callable[..., dict]) -> None:
    """A folder stands for every file in it."""
    files = make_files({"loads/registry-test.md": ""})
    slug = "alpha" if path.startswith("domains") else "reports"
    files["loads/manuals/a/b.md"] = files["loads/manuals/c.md"] = ""
    listing(files, path, slug, "[loads/manuals/a, loads/manuals/c.md]")

    parsed, problems = registry.parse_registry(files)
    entry = {**parsed.domains, **parsed.tasks}[slug]

    assert problems == []
    assert documents.listed_files(files, entry.source_documents) == [
        "loads/manuals/a/b.md",
        "loads/manuals/c.md",
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("loads/manuals", "must be a list"),
        ("[../up.md]", "not a path inside the repository"),
        ("[/etc/passwd]", "not a path inside the repository"),
        ("['C:/notes.md']", "not a path inside the repository"),
        ("[loads/manuals/]", "not a path inside the repository"),
        ("[.]", "not a path inside the repository"),
        ("[3]", "not a path inside the repository"),
        ("[loads/manuals, loads/manuals]", "listed twice"),
        ("[loads/manuals/gone.md]", "'loads/manuals/gone.md' does not exist"),
    ],
)
def test_unusable_lists_are_reported(value: str, expected: str, synced: dict[str, str]) -> None:
    """The message names the entry and the value."""
    listing(synced, "domains/registry.yml", "alpha", value)

    assert any(
        "alpha" in problem and expected in problem for problem in operations.validate(synced)
    )


@pytest.mark.parametrize("text", ["- a\n", "a.md: short\n", "a.md: 7\n", "a: [", ""])
def test_unreadable_record_is_reported(text: str, synced: dict[str, str]) -> None:
    """Validation names the file."""
    synced["tasks/reports/reviewed.yml"] = text

    assert any("tasks/reports/reviewed.yml" in item for item in operations.validate(synced))


def test_record_round_trip() -> None:
    """What is written can be read back, a fingerprint of digits included."""
    reviewed = {"b.md": "1" * 40, "a folder/a: doc.md": MARK}

    text = documents.render_record(reviewed)

    assert documents.parse_record("reviewed.yml", text) == (reviewed, [])


def test_compare() -> None:
    """New, changed and removed documents are told apart from unchanged ones."""
    current = {"same": "1", "edited": "2", "added": "3"}
    reviewed = {"same": "1", "edited": "0", "gone": "4"}

    assert documents.compare(current, reviewed) == [
        Change("added", "new"),
        Change("edited", "changed"),
        Change("gone", "removed"),
    ]
    assert documents.compare({}, {}) == []


@pytest.mark.parametrize("content", [b"one\ntwo\n", b"", b"\0\r\nbinary"])
def test_fingerprint_is_gits_blob_id(content: bytes, tmp_path: Path) -> None:
    """So the reviewed version can be read back from git."""
    result = subprocess.run(
        ["git", "hash-object", "--no-filters", "--stdin"],
        input=content,
        cwd=tmp_path,
        capture_output=True,
        check=True,
    )

    assert documents.fingerprint(content) == result.stdout.decode().strip()


def test_line_endings_change_only_binary_content() -> None:
    """A Windows checkout of a text document is not a change."""
    assert documents.fingerprint(b"a\r\nb\r\n") == documents.fingerprint(b"a\nb\n")
    assert documents.fingerprint(b"\0a\r\n") != documents.fingerprint(b"\0a\n")


@pytest.fixture
def demo(synced: dict[str, str]) -> dict[str, str]:
    """Demo documents listed by the demo domain, ``master`` and a task with one of its own."""
    onboard = operations.plan_onboard_domain(
        synced,
        operations.DEMO_DOMAIN,
        name="Demo",
        description="The demo.",
        business_owners=[BusinessOwner("Lead", "Demo Person", "demo@example.com")],
        code_owners=["@demo-owner"],
    )
    files = apply(synced, onboard)
    files["_example-sops/hr/leave.md"] = "Leave.\n"
    files["_example-sops/engineering/sql.md"] = "SQL.\n"
    listing(files, "domains/registry.yml", "hr", "[_example-sops/hr]")
    listing(files, "domains/registry.yml", "master", "[loads/manuals/leave.md]")
    listing(files, "domains/registry.yml", "alpha", "[_example-sops/hr]")
    listing(
        files, "tasks/registry.yml", "reports", "[_example-sops/engineering, loads/manuals/sql.md]"
    )
    listing(files, "tasks/registry.yml", "apps", "[_example-sops/engineering/sql.md]")
    for owner, paths in (
        (DEMO_OWNER, ["_example-sops/hr/leave.md"]),
        (MASTER_OWNER, ["loads/manuals/leave.md"]),
        ("domains/alpha", ["_example-sops/hr/leave.md"]),
        ("tasks/reports", ["_example-sops/engineering/sql.md", "loads/manuals/sql.md"]),
        ("tasks/apps", ["_example-sops/engineering/sql.md"]),
    ):
        files[f"{owner}/reviewed.yml"] = documents.render_record(dict.fromkeys(paths, MARK))
    assert operations.validate(apply(files, operations.plan_codeowners(files))) == []
    return files


def test_clearing_drops_demo_documents_and_keeps_a_teams_own(demo: dict[str, str]) -> None:
    """Nothing that was removed stays listed or recorded, and empty records go."""
    plan = operations.plan_clear_demo(demo)
    result = apply(demo, plan)
    parsed, _ = registry.parse_registry(result)

    assert operations.validate(result) == []
    assert {owner: paths for owner, paths in documents.listings(parsed).items() if paths} == {
        "tasks/reports": ("loads/manuals/sql.md",)
    }
    records, _ = operations.read_records(result, parsed)
    assert records == {"tasks/reports": {"loads/manuals/sql.md": MARK}}
    assert {"_example-sops", "domains/alpha/reviewed.yml", "tasks/apps/reviewed.yml"} <= set(
        plan.removes
    )
    assert "# Kept comment." in result["domains/registry.yml"]


def test_clearing_keeps_a_listing_of_what_master_gets_back(demo: dict[str, str]) -> None:
    """A starting document still exists afterwards, so another entry may keep listing it."""
    listing(demo, "tasks/registry.yml", "loads", f"[{MASTER_DOCUMENT}]")

    result = apply(demo, operations.plan_clear_demo(demo))

    assert MASTER_DOCUMENT in result["tasks/registry.yml"]


def test_clearing_is_refused_with_an_unreadable_record(demo: dict[str, str]) -> None:
    """It could not be rewritten safely."""
    demo["tasks/reports/reviewed.yml"] = "- a\n"

    with pytest.raises(operations.RefusedError, match="must map document paths"):
        operations.plan_clear_demo(demo)
