"""Decide what validating, onboarding and deleting mean for a repository snapshot.

Pure functions only: each operation returns a plan of files to write and folders to remove,
or raises ``RefusedError`` before anything has been touched.
"""

import io
import re
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath

import templates
import tomlkit
from brief_format import build_references
from codeowners import CODEOWNERS, build_codeowners
from documents import is_under, listings, parse_record, record_path, render_record
from marked_parts import without_marked_parts
from plan_format import build_plan_reference
from registry import (
    DOCUMENTS_FIELD,
    DOMAIN_REGISTRY,
    PLATFORM_FOLDERS,
    RESERVED_DOMAIN,
    TASK_REGISTRY,
    BusinessOwner,
    Ownership,
    Registry,
    Snapshot,
    check_structure,
    is_slug,
    parse_ownership,
    parse_registry,
)
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import DoubleQuotedScalarString
from tomlkit.exceptions import TOMLKitError

PROJECT_FILE = "pyproject.toml"
LOCK_FILE = "uv.lock"
# Folders that tools fill and can fill again, so their files are not worth naming one by one.
REBUILT_FOLDERS = frozenset({"__pycache__", "node_modules"})
README = "README.md"
REGENERATE = "uv run python analytics-platform/scripts/manage.py codeowners"
SYNC = "uv run python analytics-platform/scripts/manage.py sync"
# The example business domain that ships with the repository.
DEMO_DOMAIN = "hr"
# Demo content outside the domain folders and source folders, which are found from the
# registries. Add to this when a change puts demo content anywhere else.
DEMO_PATHS = (
    "_example-requests",
    "_example-sops",
    "data",
    ".github/workflows/cleared-demo.yml",
)
# Platform files and folders that only serve the demo's tasks. Folder and name are kept apart
# because a full path here would count as a reference to something being removed.
_SCRIPTS = "analytics-platform/scripts"
TASK_LIBRARIES = tuple(
    f"analytics-platform/libs/{name}" for name in ("analytics_data", "analytics_streamlit")
)
TASK_PLATFORM_PATHS = (
    *TASK_LIBRARIES,
    *(f"{_SCRIPTS}/{name}.py" for name in ("cube_server", "model_owners", "pipeline", "verify")),
    *(f"{_SCRIPTS}/tests/test_{name}.py" for name in ("model_owners", "pipeline", "verify")),
    "conftest.py",
    ".streamlit",
)


class RefusedError(Exception):
    """Raised when an operation must not go ahead; nothing has been changed."""

    def __init__(self, reasons: Sequence[str]) -> None:
        """Keep every reason, so they can all be reported at once."""
        super().__init__("\n".join(reasons))
        self.reasons = tuple(reasons)


@dataclass(frozen=True)
class Plan:
    """Changes to make to the repository. ``removes`` names folders or single files."""

    writes: Mapping[str, str] = field(default_factory=dict)
    removes: tuple[str, ...] = ()


def validate(files: Snapshot) -> list[str]:
    """Return every inconsistency between the registries and the repository.

    Args:
        files: Repository snapshot.

    Returns:
        One message per problem. Empty if the repository is consistent.
    """
    registry, registry_problems = parse_registry(files)
    declared, ownership_problems = parse_ownership(files, registry)
    problems = registry_problems + ownership_problems + check_structure(files, registry)
    problems += read_records(files, registry)[1]
    # Code owners built from unreadable input would only add a confusing second message.
    readable = not registry_problems and not ownership_problems
    if readable and files.get(CODEOWNERS) != build_codeowners(registry, declared):
        problems.append(f"{CODEOWNERS}: out of date (run '{REGENERATE}')")
    if not registry_problems:
        problems += [
            f"{path}: missing or out of date (run '{SYNC}')"
            for path, text in _references_for_skills(registry).items()
            if files.get(path) != text
        ]
    return problems


def read_records(
    files: Snapshot, registry: Registry
) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Read every review record.

    Args:
        files: Repository snapshot.
        registry: Parsed registries.

    Returns:
        What each owner has reviewed, and the problems with records that cannot be read.
    """
    records, problems = {}, []
    for owner in listings(registry):
        if (path := record_path(owner)) in files:
            records[owner], found = parse_record(path, files[path])
            problems += found
    return records, problems


def removal_lines(found: Mapping[str, bool]) -> list[str]:
    """Describe files about to be removed, so that work which would be lost stands out.

    Args:
        found: Whether git could restore each file, by path.

    Returns:
        One line per file, except that untracked files in a folder a tool can rebuild share one.
    """
    rebuilt: Counter[str] = Counter()
    lines = {}
    for path, restorable in found.items():
        parts = path.split("/")
        depth = next((i for i, part in enumerate(parts[:-1], 1) if part in REBUILT_FOLDERS), None)
        if restorable or depth is None:
            lines[path] = path + ("" if restorable else "  (cannot be restored from git)")
        else:
            folder = "/".join(parts[:depth]) + "/"
            rebuilt[folder] += 1
            lines[folder] = (
                f"{folder}  ({rebuilt[folder]} file(s) that can be installed or built again)"
            )
    return list(lines.values())


def plan_codeowners(files: Snapshot) -> Plan:
    """Plan regenerating the code owners file.

    Raises:
        RefusedError: If a registry or ownership file has problems.
    """
    registry, declared = _load(files)
    return _plan(files, {CODEOWNERS: build_codeowners(registry, declared)})


def plan_sync(files: Snapshot) -> Plan:
    """Plan creating missing domain folders and regenerating every generated file.

    Raises:
        RefusedError: If a registry or ownership file has problems.
    """
    registry, declared = _load(files)
    writes = _generated(registry, declared)
    for location in registry.locations():
        for slug, domain in registry.domains.items():
            folder = f"{location}/{slug}"
            if not any(path.startswith(f"{folder}/") for path in files):
                writes[f"{folder}/README.md"] = templates.domain_folder_readme(
                    folder, slug, domain.name
                )
    return _plan(files, writes)


def plan_onboard_domain(
    files: Snapshot,
    slug: str,
    *,
    name: str,
    description: str,
    business_owners: Sequence[BusinessOwner],
    code_owners: Sequence[str],
    occupied: Collection[str] = (),
) -> Plan:
    """Plan registering a domain with its documentation and task folders.

    Args:
        files: Repository snapshot.
        slug: New identifier.
        name: Display name.
        description: What the domain covers.
        business_owners: Who to contact, each with a role, name and email.
        code_owners: GitHub handles.
        occupied: Target folders that already hold files.

    Raises:
        RefusedError: If the identifier is taken or invalid, or the details are incomplete.
    """
    registry, _ = _load(files)
    _require_new(slug, registry.domains, DOMAIN_REGISTRY)
    if taken := [path for path in registry.domain_paths(slug) if path in occupied]:
        raise RefusedError([f"{path}/ already has content" for path in taken])

    entry = {
        "name": name,
        "description": description,
        "business_owners": [asdict(owner) for owner in business_owners],
        "code_owners": [DoubleQuotedScalarString(owner) for owner in code_owners],
    }
    text = _edit_yaml(files[DOMAIN_REGISTRY], lambda data: data["domains"].update({slug: entry}))
    writes = {DOMAIN_REGISTRY: text, **templates.domain_documents(slug, name)}
    for location in registry.locations():
        folder = f"{location}/{slug}"
        writes[f"{folder}/README.md"] = templates.domain_folder_readme(folder, slug, name)
    return _with_generated(files, writes)


def plan_onboard_task(
    files: Snapshot,
    slug: str,
    *,
    description: str,
    track: str,
    domain_folders: Sequence[str],
    exists: bool = False,
) -> Plan:
    """Plan registering a task with its folder, documentation and domain folders.

    Args:
        files: Repository snapshot.
        slug: New identifier, which is also the folder name.
        description: What belongs in the task.
        track: ``persistent`` if its work keeps running after delivery, ``ad_hoc`` if not.
        domain_folders: Where domain folders go inside it. Empty for none.
        exists: Whether the folder or its documentation folder is already there.

    Raises:
        RefusedError: If the identifier is taken or invalid, or the details are incomplete.
    """
    registry, _ = _load(files)
    _require_new(slug, registry.tasks, TASK_REGISTRY)
    if slug in PLATFORM_FOLDERS:
        raise RefusedError([f"'{slug}' is a platform folder"])
    if exists:
        raise RefusedError([f"{slug}/ or tasks/{slug}/ already exists"])
    if not description.strip():
        raise RefusedError(["a description is required"])

    entry = {"track": track, "domain_folders": list(domain_folders)}

    def add(data: dict) -> None:
        # An empty mapping is written as {}, and would keep that one-line style when filled.
        data["tasks"] = data["tasks"] or {}
        data["tasks"][slug] = entry

    text = _edit_yaml(files[TASK_REGISTRY], add)
    title = slug.replace("-", " ").capitalize()
    writes = {
        TASK_REGISTRY: text,
        f"{slug}/README.md": templates.task_folder_readme(title, description),
        f"tasks/{slug}/README.md": templates.task_document(slug, title),
    }
    updated, problems = parse_registry({**files, **writes})
    if problems:
        raise RefusedError(problems)
    for location in updated.tasks[slug].locations():
        for domain_slug, domain in updated.domains.items():
            folder = f"{location}/{domain_slug}"
            writes[f"{folder}/README.md"] = templates.domain_folder_readme(
                folder, domain_slug, domain.name
            )
    return _with_generated(files, writes)


def plan_delete_domain(files: Snapshot, slug: str) -> Plan:
    """Plan removing a domain, its documentation and its task folders.

    Args:
        files: Repository snapshot.
        slug: Domain to remove.

    Raises:
        RefusedError: If the domain is unknown or reserved, or anything outside it depends on it.
    """
    registry, declared = _load(files)
    if slug not in registry.domains:
        raise RefusedError([f"'{slug}' is not a registered domain"])
    if slug == RESERVED_DOMAIN or registry.domains[slug].reserved:
        raise RefusedError([f"'{slug}' is reserved and cannot be deleted"])

    targets = registry.domain_paths(slug)
    outside = _outside(files, targets)
    blockers = [
        f"{path}: declares '{slug}' as its primary domain"
        for path, ownership in declared.items()
        if path in outside and ownership.declares_primary and ownership.primary == slug
    ]
    blockers += _secondary_blockers(outside, declared, slug)
    paths = "|".join(map(re.escape, targets))
    blockers += _references(outside, rf"(?<![\w-])(?:{paths})(?![\w-])")
    if blockers:
        raise RefusedError(blockers)

    text = _edit_yaml(files[DOMAIN_REGISTRY], lambda data: data["domains"].pop(slug))
    return _with_generated(files, {DOMAIN_REGISTRY: text}, targets)


def plan_clear_demo(files: Snapshot) -> Plan:
    """Plan removing the demo domain and resetting ``master`` to what a new domain starts with.

    Source folders owned by either go too, and other entries stop listing anything removed.
    The data generator, the platform, the task folders and other domains, with the source
    folders they own, are kept.

    Args:
        files: Repository snapshot.

    Raises:
        RefusedError: If the demo is already cleared, or anything kept depends on what would
            be removed.
    """
    registry, declared = _load(files)
    if DEMO_DOMAIN not in registry.domains:
        # Without this, running it again would wipe a real repository's master data work.
        raise RefusedError([f"the demo is already cleared: '{DEMO_DOMAIN}' is not registered"])

    demo = registry.domain_paths(DEMO_DOMAIN)
    master = registry.domain_paths(RESERVED_DOMAIN)
    name = registry.domains[RESERVED_DOMAIN].name
    starting = templates.domain_documents(RESERVED_DOMAIN, name)
    for location in registry.locations():
        folder = f"{location}/{RESERVED_DOMAIN}"
        starting[f"{folder}/README.md"] = templates.domain_folder_readme(
            folder, RESERVED_DOMAIN, name
        )
    sources = tuple(
        str(PurePosixPath(path).parent)
        for path, ownership in declared.items()
        if ownership.declares_primary and ownership.primary in (DEMO_DOMAIN, RESERVED_DOMAIN)
    )
    removes = (*demo, *master, *sources, *DEMO_PATHS)
    forgotten, emptied = _forget_documents(files, registry, removes, starting)
    removes = (*removes, *emptied)
    kept = {**_outside(files, removes), **forgotten}

    blockers = _secondary_blockers(kept, declared, DEMO_DOMAIN)
    # References to demo folders, and to anything under master that will not come back.
    gone = {*demo, *sources, *_below(set(files) - set(kept) - set(starting), master)}
    paths = "|".join(map(re.escape, sorted(gone, key=len, reverse=True)))
    blockers += _references(kept, rf"(?<![\w-])(?:{paths})(?![\w-])")
    if blockers:
        raise RefusedError(blockers)

    text = _edit_yaml(
        forgotten.get(DOMAIN_REGISTRY, files[DOMAIN_REGISTRY]),
        lambda data: data["domains"].pop(DEMO_DOMAIN),
    )
    writes = {**forgotten, DOMAIN_REGISTRY: text, **starting}
    plan = _with_generated(files, writes, removes)
    # Their folders are removed first, so unchanged starting files must be written again.
    return Plan({**plan.writes, **starting}, removes)


def plan_clear_demo_and_tasks(files: Snapshot) -> Plan:
    """Plan clearing the demo and removing every task with the platform code that serves it.

    Args:
        files: Repository snapshot.

    Raises:
        RefusedError: If the demo cannot be cleared, another domain is registered, or anything
            kept depends on what would be removed.
    """
    cleared = plan_clear_demo(files)
    others = set(_load(files)[0].domains) - {DEMO_DOMAIN, RESERVED_DOMAIN}
    if others:
        raise RefusedError(
            [
                f"'{slug}' is registered, and its work in the tasks would go"
                for slug in sorted(others)
            ]
        )
    rest = _plan_remove_all_tasks({**_outside(files, cleared.removes), **cleared.writes})
    writes = {**_outside(cleared.writes, rest.removes), **rest.writes}
    return Plan(writes, (*cleared.removes, *rest.removes))


def _plan_remove_all_tasks(files: Snapshot) -> Plan:
    registry, _ = _load(files)
    folders = tuple(registry.tasks)
    removes = (*folders, *(f"tasks/{slug}" for slug in folders), *TASK_PLATFORM_PATHS)
    kept = _outside(files, removes)

    edited, blockers = {}, []
    for path, text in kept.items():
        try:
            edited[path] = without_marked_parts(text)
        except ValueError as error:
            blockers.append(f"{path}: {error}")
    names = "|".join(map(re.escape, folders))
    if folders and README in edited:
        # Comments cannot mark rows, as they would end the table.
        row = rf"^\|.*\]\((?:{names})/.*\n"
        edited[README] = re.sub(row, "", edited[README], flags=re.MULTILINE)
    for folder in (*folders, *TASK_LIBRARIES):
        if package := _package_name(files, f"{folder}/{PROJECT_FILE}"):
            blockers += _dependents(edited, package)
            if PROJECT_FILE in edited:
                edited[PROJECT_FILE] = _without_member(edited[PROJECT_FILE], folder, package)

    patterns = [re.escape(path) + r"(?![\w-])" for path in TASK_PLATFORM_PATHS if "/" in path]
    if folders:
        patterns += [rf"tasks/(?:{names})(?![\w-])", rf"(?:{names})/"]
    # The lock file is made again from the project files.
    searched = {path: text for path, text in edited.items() if path != LOCK_FILE}
    blockers += _references(searched, rf"(?<![\w-])(?:{'|'.join(patterns)})")
    if blockers:
        raise RefusedError(blockers)

    edited[TASK_REGISTRY] = _edit_yaml(
        edited[TASK_REGISTRY], lambda data: data.update({"tasks": {}})
    )
    writes = {path: text for path, text in edited.items() if text != files[path]}
    return _with_generated(files, writes, removes)


def plan_delete_task(files: Snapshot, slug: str) -> Plan:
    """Plan removing a task, its documentation, its folder and its workspace declarations.

    Args:
        files: Repository snapshot.
        slug: Task to remove.

    Raises:
        RefusedError: If the task is unknown, anything outside it refers to its paths, another
            project depends on its package, or a project file cannot be read.
    """
    registry, _ = _load(files)
    if slug not in registry.tasks:
        raise RefusedError([f"'{slug}' is not a registered task"])

    targets = (slug, f"tasks/{slug}")
    name = re.escape(slug)
    pattern = rf"(?<![\w-])(?:tasks/{name}(?![\w-])|{name}/)"
    outside = _outside(files, targets)
    blockers = _references(outside, pattern)
    writes = {}
    if package := _package_name(files, f"{slug}/{PROJECT_FILE}"):
        blockers += _dependents(outside, package)
        if PROJECT_FILE in files:
            writes[PROJECT_FILE] = _without_member(files[PROJECT_FILE], slug, package)
    if blockers:
        raise RefusedError(blockers)

    writes[TASK_REGISTRY] = _edit_yaml(files[TASK_REGISTRY], lambda data: data["tasks"].pop(slug))
    return _with_generated(files, writes, targets)


def _forget_documents(
    files: Snapshot, registry: Registry, removes: Sequence[str], restored: Collection[str]
) -> tuple[dict[str, str], tuple[str, ...]]:
    """Plan dropping what the demo clear removes from other entries' lists and records.

    ``master`` is reset, so its whole list goes. Files that will be written again are not gone.

    Returns:
        The registries and records to rewrite, and the records left empty, to be removed.

    Raises:
        RefusedError: If a record cannot be read.
    """
    records, problems = read_records(files, registry)
    if problems:
        raise RefusedError(problems)

    def gone(path: str) -> bool:
        return is_under(path, removes) and path not in restored

    writes, emptied = {}, []
    for path, section, entries in (
        (DOMAIN_REGISTRY, "domains", registry.domains),
        (TASK_REGISTRY, "tasks", registry.tasks),
    ):
        relisted = {}
        for slug, entry in entries.items():
            reset = section == "domains" and slug == RESERVED_DOMAIN
            left = [item for item in entry.source_documents if not (reset or gone(item))]
            if len(left) != len(entry.source_documents):
                relisted[slug] = left
        if relisted:
            writes[path] = _edit_yaml(files[path], _relist(section, relisted))
    for owner, reviewed in records.items():
        record = record_path(owner)
        left = {item: mark for item, mark in reviewed.items() if not gone(item)}
        # A record inside a removed folder goes with it.
        if is_under(record, removes) or len(left) == len(reviewed):
            continue
        if left:
            writes[record] = render_record(left)
        else:
            emptied.append(record)
    return writes, tuple(emptied)


def _relist(section: str, lists: Mapping[str, list[str]]) -> Callable[[dict], None]:
    """Build an edit that replaces some entries' lists of source documents."""

    def edit(data: dict) -> None:
        for slug, left in lists.items():
            if left:
                data[section][slug][DOCUMENTS_FIELD] = left
            else:
                del data[section][slug][DOCUMENTS_FIELD]

    return edit


def _load(files: Snapshot) -> tuple[Registry, dict[str, Ownership]]:
    # An unreadable ownership file may hide a dependency, so it stops every change.
    registry, problems = parse_registry(files)
    declared, ownership_problems = parse_ownership(files, registry)
    if problems or ownership_problems:
        raise RefusedError(problems + ownership_problems)
    return registry, declared


def _secondary_blockers(kept: Snapshot, declared: Mapping[str, Ownership], slug: str) -> list[str]:
    return [
        f"{path}: declares '{slug}' as a secondary domain"
        for path, ownership in declared.items()
        if path in kept and slug in ownership.secondaries
    ]


def _read_toml(files: Snapshot, path: str) -> tomlkit.TOMLDocument:
    try:
        return tomlkit.parse(files[path])
    except TOMLKitError as error:
        raise RefusedError([f"{path}: invalid TOML: {error}"]) from error


def _normalize(requirement: str) -> str:
    """Return the package a requirement such as ``Some_Name>=1`` names, as ``some-name``."""
    name = re.match(r"\s*([A-Za-z0-9._-]*)", requirement)[1]
    return re.sub(r"[-_.]+", "-", name).lower()


def _package_name(files: Snapshot, path: str) -> str | None:
    """Return the package a project file declares, or None if there is no project."""
    if path not in files:
        return None
    name = _read_toml(files, path).get("project", {}).get("name")
    return _normalize(name) if name else None


def _dependents(files: Snapshot, package: str) -> list[str]:
    """Report the projects that depend on a package.

    The root project's dependency groups are not counted: they only list the workspace.
    """
    found = []
    for path in sorted(files):
        if PurePosixPath(path).name != PROJECT_FILE:
            continue
        data = _read_toml(files, path)
        project = data.get("project", {})
        lists = [project.get("dependencies", [])]
        lists += project.get("optional-dependencies", {}).values()
        if path != PROJECT_FILE:
            lists += data.get("dependency-groups", {}).values()
        if any(
            isinstance(item, str) and _normalize(item) == package
            for items in lists
            for item in items
        ):
            found.append(f"{path}: depends on {package}")
    return found


def _without_member(text: str, folder: str, package: str) -> str:
    """Remove one workspace member from the root project file, keeping its layout."""
    data = tomlkit.parse(text)
    uv = data.get("tool", {}).get("uv", {})
    _drop(uv.get("workspace", {}).get("members", []), lambda item: item.rstrip("/") == folder)
    sources = uv.get("sources", {})
    for name in [name for name in sources if _normalize(name) == package]:
        del sources[name]
    for group in data.get("dependency-groups", {}).values():
        _drop(group, lambda item: isinstance(item, str) and _normalize(item) == package)
    return tomlkit.dumps(data)


def _drop(items: list, unwanted: Callable[[object], bool]) -> None:
    for index in reversed(range(len(items))):
        if unwanted(items[index]):
            del items[index]


def _require_new(slug: str, registered: Collection[str], registry_path: str) -> None:
    if not is_slug(slug):
        raise RefusedError([f"'{slug}' must be lowercase words joined by hyphens"])
    if slug in registered:
        raise RefusedError([f"'{slug}' is already in {registry_path}"])


def _outside(files: Snapshot, folders: Sequence[str]) -> dict[str, str]:
    return {path: text for path, text in files.items() if not is_under(path, folders)}


def _below(paths: Collection[str], folders: Sequence[str]) -> set[str]:
    """Return the files under some folders, and the sub-folders that lead to them."""
    found = set()
    for folder in folders:
        prefix = f"{folder}/"
        for path in (path for path in paths if path.startswith(prefix)):
            parts = path.removeprefix(prefix).split("/")
            found.update(prefix + "/".join(parts[:end]) for end in range(1, len(parts) + 1))
    return found


def _references(files: Snapshot, pattern: str) -> list[str]:
    found = []
    compiled = re.compile(pattern)
    for path, text in sorted(files.items()):
        if path == CODEOWNERS:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if match := compiled.search(line):
                found.append(f"{path}:{number}: refers to {match[0]}")
    return found


def _generated(registry: Registry, declared: Mapping[str, Ownership]) -> dict[str, str]:
    """Build every file that is generated from the registries."""
    return {CODEOWNERS: build_codeowners(registry, declared), **_references_for_skills(registry)}


def _references_for_skills(registry: Registry) -> dict[str, str]:
    return {**build_references(registry), **build_plan_reference()}


def _with_generated(files: Snapshot, writes: dict[str, str], removes: tuple[str, ...] = ()) -> Plan:
    result = {**_outside(files, removes), **writes}
    registry, declared = _load(result)
    return _plan(files, {**writes, **_generated(registry, declared)}, removes)


def _plan(files: Snapshot, writes: Mapping[str, str], removes: tuple[str, ...] = ()) -> Plan:
    changed = {path: text for path, text in writes.items() if files.get(path) != text}
    return Plan(changed, removes)


def _edit_yaml(text: str, edit: Callable[[dict], object]) -> str:
    """Change a YAML document while keeping its comments, quoting and layout."""
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 100
    yaml.indent(mapping=2, sequence=4, offset=2)
    data = yaml.load(text)
    edit(data)
    output = io.StringIO()
    yaml.dump(data, output)
    # Wrapping a long value leaves a space at the end of the line, which the linter rejects.
    return re.sub(r"[ \t]+$", "", output.getvalue(), flags=re.MULTILINE)
