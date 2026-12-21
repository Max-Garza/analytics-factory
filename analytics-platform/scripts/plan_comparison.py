"""Compare a plan with the one expected for a sample request.

Pure functions only. Wording and the names of new things may differ. What is built, under which task
type, on what, in which order and with which flags may not.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from catalog import split_name
from plan_checks import Review
from plan_format import Plan, WorkItem

# Whether a metric goes in a new view or an existing one is a matter of taste.
_METRIC_KINDS = frozenset({"cube", "view"})


@dataclass(frozen=True)
class Checked:
    """A plan and what the checks worked out for it."""

    plan: Plan
    review: Review


@dataclass(frozen=True)
class Comparison:
    """What is wrong with a plan, and what a person should look at."""

    failures: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


def compare_plans(expected: Checked, actual: Checked) -> Comparison:
    """Compare a plan with the expected one.

    Args:
        expected: The expected plan, checked.
        actual: The planner's, checked. It must have no problems.

    Returns:
        What makes it fail, and what only a person can judge.
    """
    wanted, got = _outcome(expected.plan), _outcome(actual.plan)
    if wanted != got:
        return Comparison((f"expected {wanted}, got {got}",))
    failures, notes = [], []
    unmatched = list(actual.review.order)
    for item in expected.review.order:
        match = _find(item, expected, unmatched, actual)
        if match is None:
            failures.append(f"missing: {_describe(item)}")
            continue
        unmatched.remove(match)
        before = _prerequisites(item, expected.review)
        if before != (after := _prerequisites(match, actual.review)):
            failures.append(
                f"{match.id}: expected after [{'; '.join(before)}], got after [{'; '.join(after)}]"
            )
        flags = set(expected.review.flags[item.id])
        found = set(actual.review.flags[match.id])
        failures += [f"{match.id}: is not flagged '{flag}'" for flag in sorted(flags - found)]
        notes += [f"{match.id}: is also flagged '{flag}'" for flag in sorted(found - flags)]
        notes += [f"{match.id}: adds {name}" for name in match.adds]
    failures += [f"not expected: {_describe(item)}" for item in unmatched]
    used, read = _used(expected.plan), _used(actual.plan)
    failures += [f"does not use {name}" for name in sorted(used - read)]
    notes += [f"also uses {name}" for name in sorted(read - used)]
    fits = {split_name(item.name)[0]: item.fit for item in expected.plan.reused}
    notes += [
        f"says that {item.name} is '{item.fit}', expected '{fits[split_name(item.name)[0]]}'"
        for item in actual.plan.reused
        if item.fit != fits.get(split_name(item.name)[0], item.fit)
    ]
    return Comparison(tuple(failures), tuple(notes))


def _outcome(plan: Plan) -> str:
    if plan.blockers:
        return "a blocked plan"
    return "work to do" if plan.work else "nothing to build"


def _effects(item: WorkItem) -> tuple[str, ...]:
    """Say what a piece of work does, without the names of new things."""
    found = set()
    whole = {name for name in item.adds if not split_name(name)[1]}
    for name in (*item.adds, *item.changes):
        entry = split_name(name)[0]
        kind = entry.partition(":")[0]
        if kind in _METRIC_KINDS:
            found.add("metrics")
        else:
            found.add(f"new {kind}" if entry in whole else f"alters {entry}")
    if item.records:
        found.add("lets people enter data")
    if item.diagnoses:
        found.add("diagnosis")
    return tuple(sorted(found))


def _describe(item: WorkItem) -> str:
    return f"{item.task}/{item.domain}: {', '.join(_effects(item))}"


def _prerequisites(item: WorkItem, review: Review) -> tuple[str, ...]:
    """Describe everything that must be finished first, directly or not."""
    items = {other.id: other for other in review.order}
    found: dict[str, None] = {}
    waiting = list(review.blocked_by[item.id])
    while waiting:
        name = waiting.pop()
        if name not in found:
            found[name] = None
            waiting += review.blocked_by[name]
    return tuple(sorted(_describe(items[name]) for name in found))


def _find(
    item: WorkItem, expected: Checked, candidates: Sequence[WorkItem], actual: Checked
) -> WorkItem | None:
    """Return the same work in the other plan, preferring one with the same prerequisites."""
    same = [other for other in candidates if _describe(other) == _describe(item)]
    before = _prerequisites(item, expected.review)
    exact = (other for other in same if _prerequisites(other, actual.review) == before)
    return next(exact, same[0] if same else None)


def _used(plan: Plan) -> set[str]:
    """Return the existing things a plan relies on, without their parts."""
    names = {item.name for item in plan.reused}
    for item in plan.work:
        names |= {*item.reads, *item.reads_current, *item.changes, *item.diagnoses}
    new = {name for item in plan.work for name in item.adds if not split_name(name)[1]}
    return {split_name(name)[0] for name in names} - new
