"""List what the repository already has: loaded tables, models, metrics and finished work.

Pure functions only. Files are found through the task registry and recognized by their form, so
nothing here names a task or a domain. To catalog another tool's files, add a reader to
``_READERS``. Reading is static: nothing is built and no server is needed.
"""

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath

from registry import (
    OWNERSHIP_FILE,
    Ownership,
    Registry,
    Snapshot,
    parse_ownership,
    primary_domain,
    source_folders,
)
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

# What a model, column, cube or member may say about itself under ``meta.sensitivity``.
SENSITIVITY = {
    "pay": "Salary amounts and pay bands.",
    "personal": "Anything that identifies one person, with or without a name.",
}
LIMITATIONS_HEADING = "Known limitations"
_SKIPPED_FOLDERS = frozenset({"tests", "templates"})
_REF = re.compile(r"\bref\(\s*['\"](\w+)['\"]\s*\)")
_SOURCE = re.compile(r"\bsource\(\s*['\"]([\w-]+)['\"]\s*,\s*['\"](\w+)['\"]\s*\)")
_PUBLISHED = re.compile(r"read_parquet\(\s*['\"](\w+)\.parquet['\"]")


@dataclass(frozen=True)
class Part:
    """One column of a model, or one member of a cube or view.

    ``origin`` is the cube member that a view's member shows.
    """

    description: str = ""
    sensitivity: tuple[str, ...] = ()
    origin: str = ""


@dataclass(frozen=True)
class Entry:
    """One thing that exists.

    ``complete`` is false when it may have parts that no file documents. ``empty`` is true for a
    seed without rows.
    """

    name: str
    path: str
    description: str = ""
    domain: str | None = None
    layer: str = ""
    parts: Mapping[str, Part] = field(default_factory=dict)
    reads: tuple[str, ...] = ()
    sensitivity: tuple[str, ...] = ()
    complete: bool = True
    empty: bool = False

    @property
    def kind(self) -> str:
        """The kind of thing it is, which starts its name."""
        return self.name.partition(":")[0]

    @property
    def task(self) -> str:
        """The task folder it is in."""
        return self.path.partition("/")[0]


@dataclass(frozen=True)
class Limitation:
    """One known problem, word for word, and the domain document that records it."""

    document: str
    text: str


@dataclass(frozen=True)
class Catalog:
    """Everything that exists, by name, and what the domains' documents say about the data."""

    entries: Mapping[str, Entry] = field(default_factory=dict)
    limitations: tuple[Limitation, ...] = ()
    documents: Mapping[str, str] = field(default_factory=dict)

    def readers(self, name: str) -> tuple[str, ...]:
        """Return every entry built from this one, directly or through others."""
        found: dict[str, None] = {}
        waiting = [name]
        while waiting:
            current = waiting.pop(0)
            for entry in self.entries.values():
                if current in entry.reads and entry.name not in found:
                    found[entry.name] = None
                    waiting.append(entry.name)
        return tuple(found)


def split_name(name: str) -> tuple[str, str]:
    """Split ``kind:entry.part`` into the entry's name and the part, which may be empty."""
    entry, _, part = name.partition(".")
    return entry, part


def build_catalog(files: Snapshot, registry: Registry) -> tuple[Catalog, list[str]]:
    """Read everything that exists.

    Args:
        files: Repository snapshot.
        registry: Parsed registries, which say where work belongs.

    Returns:
        The catalog and the problems found. Do not use a catalog that came with problems: what it
        lacks would look missing.
    """
    problems: list[str] = []
    declared, _ = parse_ownership(files, registry)
    owned = {
        path: text
        for path, text in files.items()
        if path.partition("/")[0] in registry.tasks
        and not _SKIPPED_FOLDERS & set(PurePosixPath(path).parts)
    }
    documents = dict(_yaml_files(owned, problems))
    entries: dict[str, Entry] = {}
    for read in _READERS:
        for entry in read(owned, documents, registry, problems):
            if entry.name in entries:
                first = entries[entry.name].path
                problems.append(f"{entry.name}: is in both {first} and {entry.path}")
                continue
            domain = _domain(entry.path, registry, declared)
            entries[entry.name] = replace(entry, domain=domain)
    texts = {
        path: text
        for path, text in files.items()
        if path.startswith("domains/") and path.endswith(".md")
    }
    return Catalog(entries, tuple(_limitations(texts)), texts), problems


def _yaml_files(files: Snapshot, problems: list[str]) -> Iterator[tuple[str, dict]]:
    for path, text in sorted(files.items()):
        if PurePosixPath(path).suffix not in (".yml", ".yaml"):
            continue
        try:
            data = YAML(typ="safe", pure=True).load(text)
        except YAMLError as error:
            problems.append(f"{path}: invalid YAML: {' '.join(str(error).split())}")
            continue
        if isinstance(data, dict):
            yield path, data


def _domain(path: str, registry: Registry, declared: Mapping[str, Ownership]) -> str | None:
    if domain := primary_domain(path, registry):
        return domain
    for folder in PurePosixPath(path).parents:
        if ownership := declared.get(f"{folder}/{OWNERSHIP_FILE}"):
            return ownership.primary
    return None


def _text(value: object) -> str:
    return " ".join(str(value).split()) if value else ""


def _named(data: Mapping, key: str) -> list[dict]:
    """Return the named mappings in a list. The same key may hold settings in another file."""
    items = data.get(key)
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict) and item.get("name")]


def _marks(holder: object, where: str, problems: list[str]) -> tuple[str, ...]:
    """Read ``meta.sensitivity`` from what holds the metadata."""
    meta = holder.get("meta") if isinstance(holder, dict) else None
    marks = meta.get("sensitivity", []) if isinstance(meta, dict) else []
    if not isinstance(marks, list):
        problems.append(f"{where}: 'sensitivity' must be a list")
        return ()
    for mark in marks:
        if mark not in SENSITIVITY:
            problems.append(f"{where}: '{mark}' is not one of: {', '.join(SENSITIVITY)}")
    return tuple(mark for mark in marks if mark in SENSITIVITY)


def _read_tables(
    files: Snapshot, documents: Mapping[str, dict], registry: Registry, problems: list[str]
) -> Iterator[Entry]:
    """Read the loaded tables: a file in a source's folder that gives a path and its tables."""
    folders = set(source_folders(files, registry))
    for path, data in documents.items():
        folder = PurePosixPath(path).parent
        tables = data.get("tables")
        if str(folder) in folders and "path" in data and isinstance(tables, list):
            for table in tables:
                yield Entry(f"table:{folder.name}/{table}", path, complete=False)


def _read_models(
    files: Snapshot, documents: Mapping[str, dict], registry: Registry, problems: list[str]
) -> Iterator[Entry]:
    """Read dbt models and seeds: their properties, and what their SQL reads."""
    tables = {
        (PurePosixPath(path).parent.name.replace("-", "_"), str(table)): (
            f"table:{PurePosixPath(path).parent.name}/{table}"
        )
        for path, data in documents.items()
        if "path" in data and isinstance(data.get("tables"), list)
        for table in data["tables"]
    }
    seeds = {item["name"] for data in documents.values() for item in _named(data, "seeds")}
    for key, kind, suffix in (("models", "model", ".sql"), ("seeds", "seed", ".csv")):
        described = set()
        folders = set()
        for path, data in documents.items():
            for item in _named(data, key):
                name = item["name"]
                described.add(name)
                folders.add(str(PurePosixPath(path).parent))
                own = next((p for p in files if PurePosixPath(p).name == f"{name}{suffix}"), path)
                parts = _columns(item, f"{path}: {name}", problems)
                yield Entry(
                    f"{kind}:{name}",
                    own,
                    _text(item.get("description")),
                    layer=_layer(own, registry) if kind == "model" else "",
                    parts=parts,
                    reads=_sql_reads(files[own], tables, seeds) if own != path else (),
                    sensitivity=_marks(item.get("config"), f"{path}: {name}", problems),
                    complete=bool(parts) and all(part.description for part in parts.values()),
                    empty=own != path and _is_empty_seed(own, files[own]),
                )
        for path, text in sorted(files.items()):
            file = PurePosixPath(path)
            beside = file.suffix == suffix and str(file.parent) in folders
            if beside and file.stem not in described:
                yield Entry(
                    f"{kind}:{file.stem}",
                    path,
                    layer=_layer(path, registry) if kind == "model" else "",
                    reads=_sql_reads(text, tables, seeds),
                    complete=False,
                    empty=_is_empty_seed(path, text),
                )


def _is_empty_seed(path: str, text: str) -> bool:
    return path.endswith(".csv") and len(text.strip().splitlines()) < 2


def _columns(item: Mapping, where: str, problems: list[str]) -> dict[str, Part]:
    return {
        column["name"]: Part(
            _text(column.get("description")),
            _marks(column.get("config"), f"{where}.{column['name']}", problems),
        )
        for column in _named(item, "columns")
    }


def _layer(path: str, registry: Registry) -> str:
    """Return the last folder of the registered location that holds a model."""
    for location in (*registry.locations(), *registry.source_locations()):
        if path.startswith(f"{location}/"):
            return PurePosixPath(location).name
    return ""


def _sql_reads(
    text: str, tables: Mapping[tuple[str, str], str], seeds: set[str]
) -> tuple[str, ...]:
    reads = [f"{'seed' if name in seeds else 'model'}:{name}" for name in _REF.findall(text)]
    reads += [
        tables.get((source.replace("-", "_"), table), f"table:{source}/{table}")
        for source, table in _SOURCE.findall(text)
    ]
    return tuple(dict.fromkeys(reads))


def _read_metrics(
    files: Snapshot, documents: Mapping[str, dict], registry: Registry, problems: list[str]
) -> Iterator[Entry]:
    """Read Cube cubes, then the views that show their members."""
    cubes: dict[str, Entry] = {}
    for path, data in documents.items():
        for cube in _named(data, "cubes"):
            entry = _cube(cube, path, problems)
            cubes[entry.name] = entry
            yield entry
    for path, data in documents.items():
        for view in _named(data, "views"):
            yield _view(view, path, cubes, problems)


def _cube(cube: Mapping, path: str, problems: list[str]) -> Entry:
    where = f"{path}: {cube['name']}"
    parts = {
        member["name"]: Part(
            _text(member.get("description")),
            _marks(member, f"{where}.{member['name']}", problems),
        )
        for key in ("measures", "dimensions", "segments")
        for member in _named(cube, key)
        if member.get("public", True)
    }
    return Entry(
        f"cube:{cube['name']}",
        path,
        _text(cube.get("description")),
        parts=parts,
        reads=tuple(f"model:{name}" for name in _PUBLISHED.findall(_text(cube.get("sql")))),
        sensitivity=_marks(cube, where, problems),
    )


def _view(view: Mapping, path: str, cubes: Mapping[str, Entry], problems: list[str]) -> Entry:
    """Describe a view. Its members take their description and marks from the cube's."""
    parts, reads = {}, []
    for source in view.get("cubes") or []:
        cube = f"cube:{str(source.get('join_path', '')).rpartition('.')[2]}"
        reads.append(cube)
        members = cubes[cube].parts if cube in cubes else {}
        prefix = (
            f"{source.get('alias') or cube.removeprefix('cube:')}_" if source.get("prefix") else ""
        )
        includes = source.get("includes") or []
        for item in members if includes == "*" else includes:
            name = item["name"] if isinstance(item, dict) else item
            shown = item.get("alias", name) if isinstance(item, dict) else item
            if name in (source.get("excludes") or []):
                continue
            member = members.get(name, Part())
            parts[f"{prefix}{shown}"] = Part(
                member.description, member.sensitivity, f"{cube}.{name}"
            )
    return Entry(
        f"view:{view['name']}",
        path,
        _text(view.get("description")),
        parts=parts,
        reads=tuple(dict.fromkeys(reads)),
        sensitivity=_marks(view, f"{path}: {view['name']}", problems),
    )


def _read_work(
    files: Snapshot, documents: Mapping[str, dict], registry: Registry, problems: list[str]
) -> Iterator[Entry]:
    """Read finished work: a folder with its own README, directly inside a domain folder."""
    for path, text in sorted(files.items()):
        folder = PurePosixPath(path).parent
        if PurePosixPath(path).name != "README.md" or folder.parent.name not in registry.domains:
            continue
        if str(folder.parent.parent) in registry.locations():
            yield Entry(f"work:{folder}", path, _summary(text))


def _summary(readme: str) -> str:
    """Return a README's title and first paragraph."""
    title, _, rest = readme.strip().partition("\n")
    return f"{title.lstrip('# ').strip()}: {_text(rest.strip().partition(chr(10) * 2)[0])}"


_READERS: tuple[
    Callable[[Snapshot, Mapping[str, dict], Registry, list[str]], Iterator[Entry]], ...
] = (_read_tables, _read_models, _read_metrics, _read_work)


def _limitations(documents: Mapping[str, str]) -> Iterator[Limitation]:
    for path, text in sorted(documents.items()):
        inside = False
        bullets: list[str] = []
        for line in text.splitlines():
            if line.startswith("#"):
                inside = line.lstrip("#").strip() == LIMITATIONS_HEADING
            elif inside and line.startswith("- "):
                bullets.append(line[2:])
            elif inside and bullets and line.startswith(" "):
                bullets[-1] += f" {line.strip()}"
        yield from (Limitation(path, _text(bullet)) for bullet in bullets)


def describe(catalog: Catalog) -> str:
    """Write the catalog as text for a person or the planner."""
    if not catalog.entries:
        return "The catalog is empty: no task folder holds data, metrics or finished work yet.\n"
    lines = []
    for entry in catalog.entries.values():
        facts = [entry.layer, f"domain {entry.domain}" if entry.domain else "", *entry.sensitivity]
        lines += [
            f"{entry.name} ({', '.join(fact for fact in facts if fact)})",
            f"  {entry.description or 'No description.'}",
            f"  in {entry.path}",
        ]
        if entry.empty:
            lines.append("  It has no rows yet.")
        if entry.reads:
            lines.append(f"  reads {', '.join(entry.reads)}")
        for name, part in entry.parts.items():
            marks = f" [{', '.join(part.sensitivity)}]" if part.sensitivity else ""
            lines.append(f"  .{name}{marks}{f': {part.description}' if part.description else ''}")
        if not entry.complete:
            lines.append("  Not every column is documented: others may exist.")
    if catalog.limitations:
        lines += ["", f"{LIMITATIONS_HEADING}, word for word:"]
        lines += [f"- {item.document}: {item.text}" for item in catalog.limitations]
    lines += ["", "Pay and personal data are marked. No mark means not marked, never safe."]
    return "\n".join(lines) + "\n"


def to_data(catalog: Catalog) -> dict:
    """Return the catalog as plain data, for JSON."""
    return {
        "entries": [
            {**vars(entry), "parts": {name: vars(part) for name, part in entry.parts.items()}}
            for entry in catalog.entries.values()
        ],
        "limitations": [vars(item) for item in catalog.limitations],
    }
