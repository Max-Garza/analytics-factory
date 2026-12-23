"""Parse the domain and task registries and report everything inconsistent with them.

Pure functions only. A repository is passed in as a snapshot: a mapping of repository-relative
POSIX paths to file contents.
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from templates import DOMAIN_DOCUMENTS

DOMAIN_REGISTRY = "domains/registry.yml"
TASK_REGISTRY = "tasks/registry.yml"
OWNERSHIP_FILE = "ownership.yml"
RESERVED_DOMAIN = "master"
# Top-level folders that are not tasks. Hidden folders are ignored as well.
PLATFORM_FOLDERS = frozenset(
    {
        "_data-generation",
        "_example-requests",
        "_example-sops",
        "analytics-platform",
        "domains",
        "openspec",
        "tasks",
    }
)

_SLUG = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
_HANDLE = re.compile(r"@[\w.-]+(/[\w.-]+)?")
# Only the shape of an address: whether it delivers cannot be checked offline.
_EMAIL = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")
# The optional list, in either registry, of the documents an entry depends on.
DOCUMENTS_FIELD = "source_documents"
_DOMAIN_FIELDS = {
    "name",
    "description",
    "business_owners",
    "code_owners",
    "reserved",
    DOCUMENTS_FIELD,
}
_BUSINESS_OWNER_FIELDS = ("role", "name", "email")
# Persistent work keeps running after it is delivered; ad hoc work is delivered once.
TRACKS = ("persistent", "ad_hoc")
_TASK_FIELDS = {"track", "domain_folders", "source_folders", DOCUMENTS_FIELD}

Snapshot = Mapping[str, str]


@dataclass(frozen=True)
class BusinessOwner:
    """Who to contact about a domain: the role that owns it and the person in that role."""

    role: str
    name: str
    email: str


@dataclass(frozen=True)
class Domain:
    """One business domain and who owns it."""

    slug: str
    name: str
    description: str
    business_owners: tuple[BusinessOwner, ...]
    code_owners: tuple[str, ...]
    reserved: bool = False
    source_documents: tuple[str, ...] = ()


@dataclass(frozen=True)
class Task:
    """One task folder and how the work inside it is organized.

    Domain folders belong in ``domain_folders``. Each folder directly inside one of the
    ``source_folders`` is named after a source and declares its own owner. ``track`` is one of
    ``TRACKS`` and says whether the task's work keeps running after it is delivered.
    """

    slug: str
    domain_folders: tuple[str, ...]
    source_folders: tuple[str, ...] = ()
    source_documents: tuple[str, ...] = ()
    track: str = field(kw_only=True)

    def locations(self) -> tuple[str, ...]:
        """Return the repository paths that hold this task's domain folders."""
        return tuple(str(PurePosixPath(self.slug, folder)) for folder in self.domain_folders)

    def source_locations(self) -> tuple[str, ...]:
        """Return the repository paths whose folders are organized by source."""
        return tuple(str(PurePosixPath(self.slug, folder)) for folder in self.source_folders)


@dataclass(frozen=True)
class Registry:
    """Everything both registries declare."""

    platform_owners: tuple[str, ...] = ()
    domains: Mapping[str, Domain] = field(default_factory=dict)
    tasks: Mapping[str, Task] = field(default_factory=dict)

    def locations(self) -> tuple[str, ...]:
        """Return every repository path that holds domain folders."""
        return tuple(path for task in self.tasks.values() for path in task.locations())

    def source_locations(self) -> tuple[str, ...]:
        """Return every repository path whose folders are organized by source."""
        return tuple(path for task in self.tasks.values() for path in task.source_locations())

    def domain_paths(self, slug: str) -> tuple[str, ...]:
        """Return every folder that belongs to one domain: its documentation, then its work."""
        return (f"domains/{slug}", *(f"{location}/{slug}" for location in self.locations()))


@dataclass(frozen=True)
class Ownership:
    """Who owns the folder holding one ownership file.

    ``declares_primary`` is true when the file names the primary domain itself, which only a
    source folder does; elsewhere the primary comes from the enclosing folder.
    """

    primary: str
    secondaries: tuple[str, ...] = ()
    declares_primary: bool = False


def is_slug(value: object) -> bool:
    """Say whether a value is lowercase words joined by hyphens."""
    return isinstance(value, str) and _SLUG.fullmatch(value) is not None


def parse_registry(files: Snapshot) -> tuple[Registry, list[str]]:
    """Read both registries, keeping what is usable and reporting what is not.

    Args:
        files: Repository snapshot.

    Returns:
        The registry and the problems found. Do not change the repository on the strength
        of a registry that came with problems.
    """
    problems: list[str] = []
    domain_data = _load_mapping(files, DOMAIN_REGISTRY, {"platform_owners", "domains"}, problems)
    task_data = _load_mapping(files, TASK_REGISTRY, {"tasks"}, problems)

    platform_owners = _handles(domain_data, "platform_owners", DOMAIN_REGISTRY, problems)
    domains = {}
    for slug, entry, where in _entries(domain_data, "domains", DOMAIN_REGISTRY, problems):
        domains[slug] = _parse_domain(slug, entry, where, problems)
    tasks = {}
    for slug, entry, where in _entries(task_data, "tasks", TASK_REGISTRY, problems):
        if slug in PLATFORM_FOLDERS:
            problems.append(f"{where}: is a platform folder, not a task")
            continue
        tasks[slug] = _parse_task(slug, entry, where, problems)

    if RESERVED_DOMAIN not in domains:
        problems.append(f"{DOMAIN_REGISTRY}: the '{RESERVED_DOMAIN}' domain is missing")
    elif not domains[RESERVED_DOMAIN].reserved:
        problems.append(f"{DOMAIN_REGISTRY}: '{RESERVED_DOMAIN}' must have 'reserved: true'")
    return Registry(platform_owners, domains, tasks), problems


def primary_domain(path: str, registry: Registry) -> str | None:
    """Return the domain whose folder contains this file, or None if no domain folder does."""
    for location in registry.locations():
        parts = PurePosixPath(path).parts
        depth = len(PurePosixPath(location).parts)
        inside = parts[:depth] == PurePosixPath(location).parts and len(parts) > depth + 1
        if inside and parts[depth] in registry.domains:
            return parts[depth]
    return None


def ownership_files(files: Snapshot) -> list[str]:
    """Return the paths of all ownership files."""
    return sorted(path for path in files if PurePosixPath(path).name == OWNERSHIP_FILE)


def source_folders(files: Snapshot, registry: Registry) -> list[str]:
    """Return every folder that is organized by source and so must declare its owner."""
    return sorted(
        f"{location}/{folder}"
        for location in registry.source_locations()
        for folder in _subfolders(files, location)
    )


def parse_ownership(files: Snapshot, registry: Registry) -> tuple[dict[str, Ownership], list[str]]:
    """Read every ownership file.

    Args:
        files: Repository snapshot.
        registry: Parsed registries.

    Returns:
        The ownership stated by each valid file, keyed by its path, and the problems with the
        others, including source folders that declare no primary domain.
    """
    declared: dict[str, Ownership] = {}
    problems: list[str] = []
    sources = source_folders(files, registry)
    # Source folders' own files sort before anything deeper, which inherits their primary.
    primaries: dict[str, str] = {}
    for folder in sources:
        path = f"{folder}/{OWNERSHIP_FILE}"
        if path not in files:
            problems.append(f"{folder}/: needs an {OWNERSHIP_FILE} naming its 'primary_domain'")
            continue
        ownership, found = _parse_source_ownership(files, path, registry)
        problems.extend(found)
        if ownership:
            declared[path] = ownership
            primaries[folder] = ownership.primary

    for path in ownership_files(files):
        folder = str(PurePosixPath(path).parent)
        if folder in sources:
            continue
        source = next((item for item in sources if folder.startswith(f"{item}/")), None)
        primary = primaries.get(source) if source else primary_domain(path, registry)
        if primary is None:
            # A broken source folder file has already been reported.
            if not source:
                problems.append(f"{path}: is not inside a domain folder or source folder")
            continue
        found = []
        data = _load_mapping(files, path, {"primary_domain", "secondary_domains"}, found)
        if "primary_domain" in data:
            found.append(f"{path}: 'primary_domain' is already decided by the folder it is in")
        secondaries = data.get("secondary_domains")
        if not found and not isinstance(secondaries, list):
            found.append(f"{path}: 'secondary_domains' must be a list")
        found.extend(_secondary_problems(path, secondaries, primary, registry))
        if found:
            problems.extend(dict.fromkeys(found))
        else:
            declared[path] = Ownership(primary, tuple(secondaries))
    return declared, problems


def _parse_source_ownership(
    files: Snapshot, path: str, registry: Registry
) -> tuple[Ownership | None, list[str]]:
    found: list[str] = []
    data = _load_mapping(files, path, {"primary_domain", "secondary_domains"}, found)
    primary = data.get("primary_domain")
    secondaries = data.get("secondary_domains", [])
    if not found:
        if not isinstance(primary, str) or primary not in registry.domains:
            found.append(f"{path}: 'primary_domain' must name a registered domain")
        if not isinstance(secondaries, list):
            found.append(f"{path}: 'secondary_domains' must be a list")
    found.extend(_secondary_problems(path, secondaries, primary, registry))
    if found:
        return None, list(dict.fromkeys(found))
    return Ownership(primary, tuple(secondaries), declares_primary=True), []


def _secondary_problems(
    path: str, secondaries: object, primary: object, registry: Registry
) -> Iterator[str]:
    for slug in secondaries if isinstance(secondaries, list) else []:
        if not isinstance(slug, str) or slug not in registry.domains:
            yield f"{path}: unknown domain '{slug}'"
        elif slug == primary:
            yield f"{path}: '{slug}' is already the primary domain"
        elif secondaries.count(slug) > 1:
            yield f"{path}: '{slug}' is listed twice"


def check_structure(files: Snapshot, registry: Registry) -> list[str]:
    """Report folders and documents that do not match the registries.

    Args:
        files: Repository snapshot.
        registry: Parsed registries.

    Returns:
        One message per problem.
    """
    problems = []
    for slug in registry.domains:
        for document in DOMAIN_DOCUMENTS:
            if (path := f"domains/{slug}/{document}") not in files:
                problems.append(f"{path}: missing document for domain '{slug}'")
    for slug in registry.tasks:
        for path in (f"{slug}/README.md", f"tasks/{slug}/README.md"):
            if path not in files:
                problems.append(f"{path}: missing for task '{slug}'")

    for folder in sorted(_subfolders(files, "")):
        if not folder.startswith(".") and folder not in PLATFORM_FOLDERS | set(registry.tasks):
            problems.append(f"{folder}/: not a registered task or a platform folder")
    for parent, known in (("domains", registry.domains), ("tasks", registry.tasks)):
        for folder in sorted(_subfolders(files, parent) - set(known)):
            problems.append(f"{parent}/{folder}/: has no registry entry")

    problems.extend(_missing_documents(files, registry))

    for location in registry.locations():
        present = _subfolders(files, location)
        for slug in registry.domains:
            if slug not in present:
                problems.append(f"{location}/{slug}/: missing domain folder (run 'sync')")
        for folder in sorted(present - set(registry.domains)):
            problems.append(f"{location}/{folder}/: not a registered domain")
    return problems


def _missing_documents(files: Snapshot, registry: Registry) -> Iterator[str]:
    entries = [(DOMAIN_REGISTRY, entry) for entry in registry.domains.values()]
    entries += [(TASK_REGISTRY, entry) for entry in registry.tasks.values()]
    for path, entry in entries:
        for listed in entry.source_documents:
            if listed not in files and not any(name.startswith(f"{listed}/") for name in files):
                yield f"{path}: {entry.slug}: source document '{listed}' does not exist"


def _subfolders(files: Snapshot, parent: str) -> set[str]:
    prefix = f"{parent}/" if parent else ""
    rest = (path[len(prefix) :] for path in files if path.startswith(prefix))
    return {tail.split("/", 1)[0] for tail in rest if "/" in tail}


def _load_mapping(files: Snapshot, path: str, allowed: set[str], problems: list[str]) -> dict:
    if path not in files:
        problems.append(f"{path}: file is missing")
        return {}
    try:
        data = YAML(typ="safe", pure=True).load(files[path])
    except YAMLError as error:
        problems.append(f"{path}: invalid YAML: {' '.join(str(error).split())}")
        return {}
    if not isinstance(data, dict):
        problems.append(f"{path}: must be a mapping")
        return {}
    problems.extend(f"{path}: unknown field '{key}'" for key in data if key not in allowed)
    return data


def _entries(
    data: dict, key: str, path: str, problems: list[str]
) -> Iterator[tuple[str, dict, str]]:
    entries = data.get(key)
    if not isinstance(entries, dict):
        problems.append(f"{path}: '{key}' must be a mapping")
        return
    for slug, entry in entries.items():
        where = f"{path}: {slug}"
        if not is_slug(slug):
            problems.append(f"{where}: identifier must be lowercase words joined by hyphens")
        elif not isinstance(entry, dict):
            problems.append(f"{where}: entry must be a mapping")
        else:
            yield slug, entry, where


def _non_empty_list(data: dict, key: str, where: str, problems: list[str]) -> list:
    values = data.get(key)
    if not isinstance(values, list) or not values:
        problems.append(f"{where}: '{key}' must be a non-empty list")
        return []
    return values


def _handles(data: dict, key: str, where: str, problems: list[str]) -> tuple[str, ...]:
    valid = []
    for value in _non_empty_list(data, key, where, problems):
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{where}: '{key}' has an empty or non-text value")
        elif not _HANDLE.fullmatch(value):
            problems.append(f"{where}: '{value}' in '{key}' is not a GitHub handle such as @name")
        else:
            valid.append(value)
    return tuple(valid)


def _business_owners(entry: dict, where: str, problems: list[str]) -> tuple[BusinessOwner, ...]:
    valid = []
    values = _non_empty_list(entry, "business_owners", where, problems)
    for number, value in enumerate(values, start=1):
        owner = f"{where}: business owner {number}"
        if not isinstance(value, dict):
            problems.append(f"{owner} must have a role, name and email, not only '{value}'")
            continue
        found = [
            f"{owner}: unknown field '{key}'" for key in value if key not in _BUSINESS_OWNER_FIELDS
        ]
        for key in _BUSINESS_OWNER_FIELDS:
            text = value.get(key)
            if not isinstance(text, str) or not text.strip():
                found.append(f"{owner}: '{key}' is required")
            elif key == "email" and not _EMAIL.fullmatch(text):
                found.append(f"{owner}: '{text}' is not an email address")
        if found:
            problems.extend(found)
        else:
            valid.append(BusinessOwner(**value))
    return tuple(valid)


def _parse_domain(slug: str, entry: dict, where: str, problems: list[str]) -> Domain:
    problems.extend(f"{where}: unknown field '{key}'" for key in entry if key not in _DOMAIN_FIELDS)
    texts = {}
    for key in ("name", "description"):
        value = entry.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{where}: '{key}' is required")
            value = ""
        texts[key] = value
    reserved = entry.get("reserved", False)
    if not isinstance(reserved, bool):
        problems.append(f"{where}: 'reserved' must be true or false")
    return Domain(
        slug,
        texts["name"],
        texts["description"],
        _business_owners(entry, where, problems),
        _handles(entry, "code_owners", where, problems),
        reserved is True,
        _documents(entry, where, problems),
    )


def _parse_task(slug: str, entry: dict, where: str, problems: list[str]) -> Task:
    problems.extend(f"{where}: unknown field '{key}'" for key in entry if key not in _TASK_FIELDS)
    # Both kinds of folder are checked against each other: one path cannot be organized twice.
    seen: list[str] = []
    domain_folders = _folders(entry.get("domain_folders"), "domain", seen, where, problems)
    source = _folders(entry.get("source_folders", []), "source", seen, where, problems)
    documents = _documents(entry, where, problems)
    return Task(slug, domain_folders, source, documents, track=_track(entry, where, problems))


def _track(entry: dict, where: str, problems: list[str]) -> str:
    """Return the task's track, or an empty string after reporting a missing or unknown one."""
    if "track" not in entry:
        problems.append(f"{where}: 'track' is required: {' or '.join(TRACKS)}")
        return ""
    track = entry["track"]
    if track not in TRACKS:
        problems.append(f"{where}: track '{track}' is not {' or '.join(TRACKS)}")
        return ""
    return track


def _documents(entry: dict, where: str, problems: list[str]) -> tuple[str, ...]:
    values = entry.get(DOCUMENTS_FIELD, [])
    if not isinstance(values, list):
        problems.append(f"{where}: '{DOCUMENTS_FIELD}' must be a list")
        return ()
    valid: list[str] = []
    for value in values:
        if not _is_repository_path(value):
            problems.append(f"{where}: '{value}' is not a path inside the repository")
        elif value in valid:
            problems.append(f"{where}: '{value}' is listed twice")
        else:
            valid.append(value)
    return tuple(valid)


def _is_repository_path(value: object) -> bool:
    """Say whether a value is a plain relative POSIX path that stays inside the repository."""
    if not isinstance(value, str) or "\\" in value or ":" in value:
        return False
    path = PurePosixPath(value)
    return str(path) == value != "." and not path.is_absolute() and ".." not in path.parts


def _folders(
    folders: object, kind: str, seen: list[str], where: str, problems: list[str]
) -> tuple[str, ...]:
    if not isinstance(folders, list):
        problems.append(f"{where}: '{kind}_folders' must be a list")
        return ()
    valid: list[str] = []
    for folder in folders:
        if folder != "." and not (
            isinstance(folder, str) and all(is_slug(part) for part in folder.split("/"))
        ):
            problems.append(f"{where}: '{folder}' is not '.' or a folder path inside the task")
        elif any(_overlaps(folder, other) for other in seen):
            problems.append(f"{where}: {kind} folder '{folder}' repeats or overlaps another")
        else:
            valid.append(folder)
            seen.append(folder)
    return tuple(valid)


def _overlaps(first: str, second: str) -> bool:
    a, b = PurePosixPath(first).parts, PurePosixPath(second).parts
    shorter = min(len(a), len(b))
    return a[:shorter] == b[:shorter]
