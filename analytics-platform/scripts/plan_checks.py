"""Check a plan against what exists, and work out its order and risk flags.

Pure functions only. The planner states facts: what a request reuses, and what each piece of work
adds and reads. Every conclusion is drawn here, so that a forgotten dependency shows up as a name
that does not exist.
"""

import difflib
import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from catalog import SENSITIVITY, Catalog, split_name
from plan_format import DIFFERS, KNOWN_PROBLEM, Plan, WorkItem
from registry import Registry, is_slug


@dataclass(frozen=True)
class Review:
    """What the checks found, and what follows from the plan.

    ``order`` holds the work so that everything comes after what blocks it. The mappings are keyed
    by the identifier of the work.
    """

    problems: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    order: tuple[WorkItem, ...] = ()
    blocked_by: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    flags: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    affects: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


def overlaps(first: str, second: str) -> bool:
    """Say whether two names mean the same thing, or one is a part of the other."""
    if first == second:
        return True
    (one, part), (other, other_part) = split_name(first), split_name(second)
    return one == other and not (part and other_part)


def check_plan(plan: Plan, catalog: Catalog, registry: Registry) -> Review:
    """Check a plan against what exists and work out what follows from it.

    Args:
        plan: A plan that was read without problems.
        catalog: What exists.
        registry: Parsed registries, which hold the task types and domains.

    Returns:
        Every problem and warning at once, with the order and flags. Those are empty when the work
        cannot be ordered.
    """
    names = _Names(plan, catalog)
    problems = [
        *_identifier_problems(plan),
        *_reuse_problems(plan, names),
        *_blocker_problems(plan, catalog),
        *_shared_problems(plan, names),
    ]
    for item in plan.work:
        problems += _placement_problems(item, catalog, registry)
        problems += _name_problems(item, names)
        problems += _completeness_problems(item, catalog)
    problems += _doubt_problems(plan, catalog)
    problems += _data_circle_problems(plan, catalog)
    blocked_by = _blocked_by(plan.work)
    order, circle = _sort(plan.work, blocked_by)
    if circle:
        problems.append(
            f"these wait for each other: {' -> '.join(circle)}. If one needs something only as it "
            "is today, list it under 'reads_current'"
        )
        order, blocked_by = (), {}
    return Review(
        tuple(dict.fromkeys(problems)),
        tuple(dict.fromkeys(names.warnings)),
        order,
        blocked_by,
        _flags(order, blocked_by, catalog),
        {item.id: found for item in order if (found := _affected(item, catalog))},
    )


class _Names:
    """Looks names up in the catalog and the plan, collecting what could not be confirmed."""

    def __init__(self, plan: Plan, catalog: Catalog) -> None:
        self.catalog = catalog
        self.added = {name for item in plan.work for name in item.adds}
        self.shared = [item.name for item in plan.shared]
        self.warnings: list[str] = []

    def documented(self, name: str) -> bool:
        """Say whether the catalog lists it for certain."""
        entry, part = split_name(name)
        found = self.catalog.entries.get(entry)
        return found is not None and (not part or part in found.parts)

    def exists(self, name: str, where: str) -> bool:
        """Say whether the catalog has it, with a warning where its files do not tell."""
        if self.documented(name):
            return True
        found = self.catalog.entries.get(split_name(name)[0])
        if found is None or found.complete:
            return False
        self.warnings.append(
            f"{where}: '{name}' could not be confirmed: {found.path} does not document every column"
        )
        return True

    def missing(self, name: str) -> str:
        """Describe an unknown name, with similar ones."""
        entry, part = split_name(name)
        if part and entry in self.catalog.entries:
            close = difflib.get_close_matches(part, self.catalog.entries[entry].parts, cutoff=0.5)
            similar = [f"{entry}.{other}" for other in close]
        else:
            similar = difflib.get_close_matches(entry, self.catalog.entries, cutoff=0.6)
        hint = f"; similar: {', '.join(similar)}" if similar else ""
        return f"'{name}' does not exist, and nothing in the plan adds it{hint}"


def _identifier_problems(plan: Plan) -> Iterator[str]:
    ids = [item.id for item in plan.work]
    for name in dict.fromkeys(ids):
        if not is_slug(name):
            yield f"{name}: an identifier is lowercase words joined by hyphens"
        if ids.count(name) > 1:
            yield f"{name}: two pieces of work have this identifier"
    for question in plan.questions:
        for name in question.about:
            if name not in ids:
                yield f"question '{question.ask}': '{name}' in 'about' is not a piece of work here"
    delivered: dict[str, str] = {}
    for item in plan.work:
        for name in dict.fromkeys((*item.adds, *item.changes)):
            if name in delivered:
                yield f"{item.id}: '{name}' is already delivered by {delivered[name]}"
            delivered.setdefault(name, item.id)


def _reuse_problems(plan: Plan, names: _Names) -> Iterator[str]:
    known = {(item.document, item.text) for item in names.catalog.limitations}
    for item in plan.reused:
        if not names.exists(item.name, "reused"):
            yield f"reused: {names.missing(item.name)}"
        if item.fit == KNOWN_PROBLEM and (item.document, item.says) not in known:
            yield (
                f"reused: {item.name}: '{item.document or 'no document'}' does not list the "
                f"limitation '{item.says}'. Quote one from the catalog, word for word"
            )
        if item.fit == DIFFERS and not (plan.work or plan.questions or plan.blockers):
            yield (
                f"reused: {item.name} is defined differently, so the plan needs work or a question "
                "about it"
            )
    covered = {split_name(item.name)[0] for item in plan.reused}
    for work in plan.work:
        for name in (*work.reads, *work.reads_current):
            entry = split_name(name)[0]
            if name in names.added:
                continue
            if entry in names.catalog.entries and entry not in covered:
                yield f"{work.id}: reads '{name}': list {entry} under 'reused' and say if it fits"


def _blocker_problems(plan: Plan, catalog: Catalog) -> Iterator[str]:
    if plan.blockers and plan.work:
        yield "a plan with blockers has no work: nothing starts until the data has a source"
    if not (plan.blockers or plan.work or plan.reused or plan.shared):
        yield "the plan reuses nothing, builds nothing and is not blocked"
    for blocker in plan.blockers:
        for path in blocker.looked_in:
            if path not in catalog.documents:
                yield f"blockers: there is no domain document '{path}'"


def _shared_problems(plan: Plan, names: _Names) -> Iterator[str]:
    for item in plan.shared:
        if names.documented(item.name):
            yield f"shared: '{item.name}' exists now: move it to 'reused'"
        elif item.name in names.added:
            yield f"shared: '{item.name}' is also added here: keep only one"


def _placement_problems(item: WorkItem, catalog: Catalog, registry: Registry) -> Iterator[str]:
    """Report work under the wrong task type or domain.

    Which task type holds which kind of thing is learned from what exists, not written here.
    """
    task = registry.tasks.get(item.task)
    if not task:
        yield f"{item.id}: '{item.task}' is not a task type; use: {', '.join(registry.tasks)}"
    if item.domain not in registry.domains:
        yield f"{item.id}: '{item.domain}' is not a domain; use: {', '.join(registry.domains)}"
    if not task or item.domain not in registry.domains:
        return
    for name in item.adds:
        kind, _, path = split_name(name)[0].partition(":")
        if kind == "work":
            folders = [f"{location}/{item.domain}/" for location in task.locations()]
            own = next((folder for folder in folders if path.startswith(folder)), None)
            if not own or "/" in path.removeprefix(own):
                yield f"{item.id}: '{name}' must be a folder directly in {' or '.join(folders)}"
            continue
        used = {entry.task for entry in catalog.entries.values() if entry.kind == kind}
        if used and item.task not in used:
            yield f"{item.id}: '{name}' belongs to {', '.join(sorted(used))}, not to {item.task}"
    for name in item.changes:
        found = catalog.entries.get(split_name(name)[0])
        if found and found.task != item.task:
            yield f"{item.id}: '{name}' belongs to {found.task}, not to {item.task}"


def _name_problems(item: WorkItem, names: _Names) -> Iterator[str]:
    for name in item.adds:
        entry, part = split_name(name)
        if names.documented(name):
            yield f"{item.id}: '{name}' already exists: reuse it, or list it under 'changes'"
        elif part and entry not in names.catalog.entries and entry not in names.added:
            yield f"{item.id}: adds '{name}', but {names.missing(entry)}"
        elif part and entry in names.catalog.entries:
            # Only for its warning: an undocumented column of this name may already be there.
            names.exists(name, item.id)
    for name in (*item.changes, *item.diagnoses, *item.reads_current):
        if not names.exists(name, item.id):
            yield f"{item.id}: {names.missing(name)}"
    for name in (*item.reads, *item.records):
        planned = name in names.added or name in names.shared
        if not planned and not names.exists(name, item.id):
            yield f"{item.id}: {names.missing(name)}"
    for name in item.records:
        if name.partition(":")[0] not in ("seed", "table"):
            yield f"{item.id}: 'records' names a seed or a table, not '{name}'"


def _completeness_problems(item: WorkItem, catalog: Catalog) -> Iterator[str]:
    if not (item.adds or item.changes or item.records or item.diagnoses):
        yield f"{item.id}: must add, change, record or diagnose something"
    whole = [name for name in item.adds if not split_name(name)[1]]
    if any(name.startswith("model:") for name in whole):
        for key in ("row", "keys", "joins"):
            if not getattr(item, key):
                yield f"{item.id}: a new model needs '{key}'"
    if any(name.startswith(("cube:", "view:")) for name in item.adds) and not item.definitions:
        yield f"{item.id}: a new metric needs 'definitions'"
    for name in whole:
        if name.startswith("view:") and not any(
            other != name and overlaps(other, name) for other in item.adds
        ):
            yield f"{item.id}: list the members that '{name}' adds, such as '{name}.<metric>'"
        table = name.rpartition("/")[2]
        document = catalog.documents.get(item.described_in, "")
        if name.startswith("table:") and not re.search(rf"\b{re.escape(table)}\b", document):
            yield (
                f"{item.id}: '{name}' has no known source: 'described_in' must name a domain "
                "document that mentions it. Otherwise the plan is blocked"
            )
    for flag in item.flags:
        if flag not in SENSITIVITY:
            yield f"{item.id}: '{flag}' is not a flag; use: {', '.join(SENSITIVITY)}"


def _doubt_problems(plan: Plan, catalog: Catalog) -> Iterator[str]:
    """Report work that relies on, or would correct, something still being diagnosed."""
    doubts = {name for item in plan.work for name in item.diagnoses}
    spread = {other for name in doubts for other in _built_from(name, catalog)}
    doubted_entries = {split_name(name)[0] for name in spread}
    for item in plan.work:
        if item.diagnoses:
            continue
        used = [
            name
            for name in (*item.reads, *item.reads_current, *item.changes)
            if any(overlaps(name, doubt) for doubt in spread)
        ]
        # Changing what the doubted thing is built from would be a guess at the correction.
        used += [
            name
            for name in item.changes
            if doubted_entries & set(catalog.readers(split_name(name)[0]))
        ]
        for name in dict.fromkeys(used):
            yield (
                f"{item.id}: '{name}' is in doubt until the diagnosis is done: plan this work in a "
                "later version"
            )


def _data_circle_problems(plan: Plan, catalog: Catalog) -> Iterator[str]:
    """Report tables that would be built from each other.

    The order of the work does not show this: an existing column can be read today, but its model
    cannot also be built from whatever reads it.
    """
    sources = {
        entry.name: set(entry.reads) for entry in catalog.entries.values() if _is_table(entry.name)
    }
    for item in plan.work:
        built = {split_name(name)[0] for name in (*item.adds, *item.changes)}
        read = {split_name(name)[0] for name in item.reads if name not in item.adds}
        for name in filter(_is_table, built):
            sources[name] = sources.get(name, set()) | (read - built)
    for item in plan.work:
        for name in sorted({split_name(name)[0] for name in (*item.adds, *item.changes)}):
            for source in sorted(sources.get(name, ())):
                if name in _all_sources(source, sources):
                    yield (
                        f"{item.id}: '{name}' would be built from '{source}', which is itself "
                        f"built from '{name}'. Read something further upstream instead"
                    )


def _is_table(name: str) -> bool:
    return name.partition(":")[0] in ("model", "seed")


def _all_sources(name: str, sources: Mapping[str, Collection[str]]) -> set[str]:
    """Return a table with everything it is built from, directly or not."""
    found: set[str] = set()
    waiting = [name]
    while waiting:
        if (current := waiting.pop()) not in found:
            found.add(current)
            waiting += sources.get(current, ())
    return found


def _built_from(name: str, catalog: Catalog) -> set[str]:
    """Return a name with everything that shows it or is built from it."""
    entry, part = split_name(name)
    if entry not in catalog.entries:
        return {name}
    found = catalog.entries[entry]
    if not part or found.kind not in ("cube", "view"):
        return {name, *catalog.readers(entry)}
    origin = found.parts[part].origin if part in found.parts else ""
    same = {name, origin} - {""}
    return same | {
        f"{other.name}.{shown}"
        for other in catalog.entries.values()
        for shown, member in other.parts.items()
        if member.origin in same
    }


def _needs(item: WorkItem) -> tuple[str, ...]:
    """Return what must be there first: what it reads or fills, and what it adds parts to."""
    extended = {split_name(name)[0] for name in item.adds if split_name(name)[1]}
    return (*item.reads, *item.records, *sorted(extended - set(item.adds)))


def _delivered(item: WorkItem, reader: WorkItem) -> tuple[str, ...]:
    # Two tools that fill the same table do not wait for each other.
    filled = [name for name in item.records if name not in reader.records]
    return (*item.adds, *item.changes, *filled)


def _blocked_by(work: Sequence[WorkItem]) -> dict[str, tuple[str, ...]]:
    """Work out what each piece of work waits for: whatever delivers something it needs."""
    return {
        item.id: tuple(
            other.id
            for other in work
            if other is not item
            and any(
                overlaps(delivered, need)
                for delivered in _delivered(other, item)
                for need in _needs(item)
            )
        )
        for item in work
    }


def _sort(
    work: Sequence[WorkItem], blocked_by: Mapping[str, Collection[str]]
) -> tuple[tuple[WorkItem, ...], list[str]]:
    """Put work after what blocks it, otherwise in the plan's order.

    Returns:
        The order, and a circle of identifiers if there is one.
    """
    ordered: list[WorkItem] = []
    waiting = list(work)
    while waiting:
        left = {item.id for item in waiting}
        ready = next((item for item in waiting if not left & set(blocked_by[item.id])), None)
        if not ready:
            path = [waiting[0].id]
            while path[-1] not in path[:-1]:
                path.append(next(name for name in blocked_by[path[-1]] if name in left))
            return tuple(ordered), path[path.index(path[-1]) :]
        ordered.append(ready)
        waiting.remove(ready)
    return tuple(ordered), []


def _flags(
    order: Sequence[WorkItem], blocked_by: Mapping[str, Sequence[str]], catalog: Catalog
) -> dict[str, tuple[str, ...]]:
    """Flag work that touches marked data, and whatever is built on that work."""
    flags: dict[str, tuple[str, ...]] = {}
    for item in order:
        found = set(item.flags)
        used = (*item.reads, *item.reads_current, *item.changes, *item.records, *item.diagnoses)
        for name in used:
            found |= _marks(name, catalog)
        for other in blocked_by[item.id]:
            found |= set(flags[other])
        flags[item.id] = tuple(mark for mark in SENSITIVITY if mark in found)
    return flags


def _marks(name: str, catalog: Catalog) -> set[str]:
    entry, part = split_name(name)
    if entry not in catalog.entries:
        return set()
    found = catalog.entries[entry]
    parts = [each for shown, each in found.parts.items() if part in ("", shown)]
    return set(found.sensitivity) | {mark for each in parts for mark in each.sensitivity}


def _affected(item: WorkItem, catalog: Catalog) -> tuple[str, ...]:
    """Return what else shows, or is built from, the things a piece of work changes."""
    found: dict[str, None] = {}
    for name in item.changes:
        found |= dict.fromkeys(sorted(_built_from(name, catalog) - set(item.changes)))
    return tuple(found)
