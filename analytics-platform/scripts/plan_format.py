"""Define what a plan contains, read one and describe the format to the planner.

Pure functions only. The definitions here are the only ones: the checks in ``plan_checks``, the
posted comment and the planner skill's reference are all built from them.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields

from brief_format import publishing_problems
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

PLAN_REFERENCE = (
    "analytics-platform/claude-plugins/platform/skills/request-plan/references/plan-format.md"
)
FITS, DIFFERS, KNOWN_PROBLEM = "fits", "differs", "known-problem"
REQUESTER, CODE_OWNER = "requester", "code-owner"
# What a reviewer can read in a few minutes. Going over it is only a warning.
VISIBLE_WORDS = 500
KINDS = ("table", "model", "seed", "cube", "view", "work")
_NAME = re.compile(rf"(?:{'|'.join(KINDS)}):[\w-]+(?:/[\w-]+)*(?:\.\w+)?")
_MARKUP = re.compile(r"`{3}|<[A-Za-z/!]|\]\(")
_LONGEST_TEXT = 300
_ADDRESS = re.compile(r"\bhttps?:|\bwww\.", re.IGNORECASE)


@dataclass(frozen=True)
class Field:
    """One field of a plan.

    ``kind`` is ``text``, ``texts``, ``name``, ``names``, ``number``, ``choice`` or ``entries``.
    ``limit`` is the longest text allowed, in characters.
    """

    name: str
    kind: str
    meaning: str
    required: bool = False
    limit: int = _LONGEST_TEXT
    options: tuple[str, ...] = ()
    entries: tuple["Field", ...] = ()


REUSED_FIELDS = (
    Field("name", "name", "Name from the catalog.", True),
    Field(
        "fit",
        "choice",
        f"`{FITS}`; `{DIFFERS}` if it is defined differently from the request; or "
        f"`{KNOWN_PROBLEM}`.",
        True,
        options=(FITS, DIFFERS, KNOWN_PROBLEM),
    ),
    Field("note", "text", "Why. If it differs, give both definitions.", True),
    Field("document", "text", f"For `{KNOWN_PROBLEM}`: the document that records it."),
    Field("says", "text", f"For `{KNOWN_PROBLEM}`: the limitation, word for word.", limit=500),
)
WORK_FIELDS = (
    Field("id", "text", "Short identifier. Keep it when you revise the plan.", True, 40),
    Field("title", "text", "What is delivered, in one line.", True, 90),
    Field("task", "text", "One task type from the task registry.", True),
    Field("domain", "text", "The domain that will own it.", True),
    Field("adds", "names", "New things, and new parts of existing ones."),
    Field("changes", "names", "Existing things it alters."),
    Field("records", "names", "Tables whose content people enter through it, for a write tool."),
    Field("diagnoses", "names", "Existing things whose correctness is in doubt."),
    Field("reads", "names", "Everything it needs, existing or added by other work in the plan."),
    Field(
        "reads_current",
        "names",
        "Existing things it needs only as they are today, though other work here changes them.",
    ),
    Field("row", "text", "Required for a new model: what one row represents."),
    Field("keys", "texts", "Required for a new model: what identifies a row."),
    Field("joins", "texts", "Required for a new model: what it joins to, and on what, or `None`."),
    Field(
        "definitions",
        "entries",
        "What each new metric or term means, in plain words. Required for a new metric.",
        entries=(
            Field("term", "text", "The metric or term.", True, 80),
            Field("means", "text", "Its meaning, without code.", True),
        ),
    ),
    Field(
        "described_in",
        "text",
        "Required for a new source table: the domain document that describes it.",
    ),
    Field("flags", "texts", "Risks to add to the derived flags: `pay` or `personal`."),
)
PLAN_FIELDS = (
    Field("summary", "text", "What the request comes down to, in two or three sentences.", True),
    Field("changed", "text", "For a later version: what changed since the last one, and why."),
    Field(
        "reused",
        "entries",
        "What exists and matters here: all that is read, and what looks right but `differs`.",
        entries=REUSED_FIELDS,
    ),
    Field(
        "work",
        "entries",
        "What must be built, changed or diagnosed. Leave it out if nothing must.",
        entries=WORK_FIELDS,
    ),
    Field(
        "shared",
        "entries",
        "What another open request will deliver and this one needs too.",
        entries=(
            Field("name", "name", "Its name in the other plan.", True),
            Field("issue", "number", "The other request's issue number.", True),
        ),
    ),
    Field(
        "blockers",
        "entries",
        "Data that no known source has. A plan with one has no work.",
        entries=(
            Field("missing", "text", "The data that is missing.", True),
            Field("looked_in", "texts", "The domain documents checked.", True),
            Field("ask", "text", "What a person must find out.", True),
        ),
    ),
    Field("risks", "texts", "What could go wrong that the reviewer should know."),
    Field(
        "questions",
        "entries",
        "What the brief and the repository do not settle.",
        entries=(
            Field("ask", "text", "The question.", True),
            Field(
                "to",
                "choice",
                f"`{REQUESTER}` for a definition or the scope; otherwise `{CODE_OWNER}`.",
                True,
                options=(REQUESTER, CODE_OWNER),
            ),
            Field(
                "about",
                "texts",
                "The `id` of each piece of work whose pull request needs the answer. Leave it out "
                "if all of them do.",
            ),
        ),
    ),
)


@dataclass(frozen=True)
class Reused:
    """Something that exists, and whether it fits the request."""

    name: str
    fit: str
    note: str
    document: str = ""
    says: str = ""


@dataclass(frozen=True)
class Definition:
    """What a term means."""

    term: str
    means: str


@dataclass(frozen=True)
class WorkItem:
    """One piece of work, which becomes one sub-issue. The fields are those in ``WORK_FIELDS``."""

    id: str
    title: str
    task: str
    domain: str
    adds: tuple[str, ...] = ()
    changes: tuple[str, ...] = ()
    records: tuple[str, ...] = ()
    diagnoses: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()
    reads_current: tuple[str, ...] = ()
    row: str = ""
    keys: tuple[str, ...] = ()
    joins: tuple[str, ...] = ()
    definitions: tuple[Definition, ...] = ()
    described_in: str = ""
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Shared:
    """Something that another request will deliver."""

    name: str
    issue: int


@dataclass(frozen=True)
class Blocker:
    """Data that no known source has."""

    missing: str
    looked_in: tuple[str, ...]
    ask: str


@dataclass(frozen=True)
class Question:
    """Something a person must settle, and the pieces of work that need it; none means all."""

    ask: str
    to: str
    about: tuple[str, ...] = ()


@dataclass(frozen=True)
class Plan:
    """A plan as written. Only one that passed ``check_plan`` is known to make sense."""

    summary: str = ""
    changed: str = ""
    reused: tuple[Reused, ...] = ()
    work: tuple[WorkItem, ...] = ()
    shared: tuple[Shared, ...] = ()
    blockers: tuple[Blocker, ...] = ()
    risks: tuple[str, ...] = ()
    questions: tuple[Question, ...] = ()


_ENTRIES = {
    "reused": Reused,
    "work": WorkItem,
    "shared": Shared,
    "blockers": Blocker,
    "questions": Question,
    "definitions": Definition,
}


def parse_plan(text: str) -> tuple[Plan, list[str]]:
    """Read a plan file.

    Args:
        text: Content of the file, which is YAML.

    Returns:
        The plan and the problems with its form. A plan with problems is empty.
    """
    try:
        data = YAML(typ="safe", pure=True).load(text)
    except YAMLError as error:
        return Plan(), [f"invalid YAML: {' '.join(str(error).split())}"]
    if data is None:
        return Plan(), ["the plan is empty"]
    return read_plan(data)


def read_plan(data: object) -> tuple[Plan, list[str]]:
    """Read a plan from plain data, as ``parse_plan`` does from text."""
    problems: list[str] = []
    values = _read_fields(data, PLAN_FIELDS, "the plan", problems)
    return (Plan(), problems) if problems else (_build(Plan, values), [])


def to_data(item: object) -> dict:
    """Return a plan, or a part of one, as plain data without its empty fields."""
    data = {}
    for own in fields(item):
        value = getattr(item, own.name)
        if value in ("", ()):
            continue
        if isinstance(value, tuple):
            value = [each if isinstance(each, str) else to_data(each) for each in value]
        data[own.name] = value
    return data


def _build(kind: type, values: Mapping[str, object]) -> object:
    built = {}
    for name, value in values.items():
        if name in _ENTRIES:
            value = tuple(_build(_ENTRIES[name], each) for each in value)
        built[name] = value
    return kind(**built)


def _read_fields(
    data: object, known: Sequence[Field], where: str, problems: list[str]
) -> dict[str, object]:
    if not isinstance(data, dict):
        problems.append(f"{where} must be a mapping of fields")
        return {}
    names = [item.name for item in known]
    problems += [
        f"{where}: '{key}' is not a field; use: {', '.join(names)}"
        for key in data
        if key not in names
    ]
    values = {}
    for item in known:
        if data.get(item.name) in (None, "", []):
            if item.required:
                problems.append(f"{where}: '{item.name}' is required")
            continue
        value = _read_value(data[item.name], item, f"{where}: '{item.name}'", problems)
        if value is not None:
            values[item.name] = value
    return values


def _read_value(value: object, item: Field, where: str, problems: list[str]) -> object:
    if item.kind == "number":
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
        problems.append(f"{where} must be an issue number")
        return None
    if item.kind in ("text", "name", "choice"):
        return _read_text(value, item, where, problems)
    if not isinstance(value, list):
        problems.append(f"{where} must be a list")
        return None
    if item.kind == "entries":
        # A piece of work is named by its identifier, which says more than its position.
        labels = [
            each["id"] if isinstance(each, dict) and each.get("id") else f"{item.name} {number}"
            for number, each in enumerate(value, start=1)
        ]
        return tuple(
            _read_fields(each, item.entries, str(label), problems)
            for each, label in zip(value, labels, strict=True)
        )
    texts = [_read_text(each, item, where, problems) for each in value]
    return tuple(text for text in texts if text)


def _read_text(value: object, item: Field, where: str, problems: list[str]) -> str | None:
    if not isinstance(value, str):
        hint = "; put a text with a colon in quotes" if isinstance(value, dict) else ""
        problems.append(f"{where} must be text, not '{value}'{hint}")
        return None
    text = " ".join(value.split())
    if item.kind in ("name", "names"):
        # The pattern leaves no room for anything unsafe.
        if not _NAME.fullmatch(text):
            problems.append(f"{where}: '{text}' is not a name such as 'model:<name>'")
        return text
    if len(text) > item.limit:
        problems.append(f"{where} has {len(text)} characters: shorten it to {item.limit}")
    problems.extend(f"{where} {problem}" for problem in publishing_problems(text))
    if _MARKUP.search(text):
        problems.append(f"{where} contains markup or code: use plain words")
    if _ADDRESS.search(text):
        problems.append(f"{where} contains a web address")
    if item.kind == "choice" and text not in item.options:
        problems.append(f"{where} is '{text}': use one of: {', '.join(item.options)}")
    return text


def build_plan_reference() -> dict[str, str]:
    """Build the reference that travels with the planner skill, by repository path."""
    lines = [
        "<!-- Generated by analytics-platform/scripts/manage.py sync. Do not edit. -->",
        "",
        "# Plan format",
        "",
        "A plan is one YAML file. Leave out a field that does not apply.",
        "",
        "Names have the form `kind:name`, as in the catalog. A column, metric or dimension follows",
        f"a dot: `view:<name>.<metric>`. Kinds: {', '.join(f'`{kind}`' for kind in KINDS)}.",
        "A `table` is `table:<source>/<table>`, and finished work is `work:<folder>`.",
        "",
        "```yaml",
        _EXAMPLE.rstrip(),
        "```",
        "",
        "Not in the file, as scripts work them out: the order, what blocks what, the flags for",
        "pay and personal data, who reviews the plan, and whether it is blocked.",
        "",
        f"A text has at most {_LONGEST_TEXT} characters, unless its field says otherwise. The",
        f"whole plan should stay near {VISIBLE_WORDS} words as posted. Going over only warns:",
        "shorten the wording, and keep every risk, question and name in `reads`.",
        "",
        "Put a text with a colon in double quotes, or write it on the lines after `>-`. Otherwise",
        "YAML reads what is before the colon as a field.",
        *_field_table("Plan", PLAN_FIELDS),
    ]
    for item in PLAN_FIELDS:
        if item.entries:
            lines += _field_table(f"`{item.name}`", item.entries)
    for item in WORK_FIELDS:
        if item.entries:
            lines += _field_table(f"`{item.name}` of a piece of work", item.entries)
    return {PLAN_REFERENCE: "\n".join(lines) + "\n"}


def _field_table(title: str, known: Sequence[Field]) -> list[str]:
    lines = ["", f"## {title}", "", "| Field | Required | What it holds |", "|---|---|---|"]
    kinds = {"texts": "A list. ", "names": "A list of names. ", "entries": "A list. "}
    for item in known:
        needed = "yes" if item.required else ""
        limit = "" if item.limit == _LONGEST_TEXT else f" At most {item.limit} characters."
        meaning = f"{kinds.get(item.kind, '')}{item.meaning}{limit}"
        lines.append(f"| `{item.name}` | {needed} | {meaning} |")
    return lines


_EXAMPLE = """\
summary: <what is there, what is missing and what follows>
reused:
  - name: model:<mart>
    fit: fits
    note: <what it holds and why that is what the request means>
work:
  - id: <short-name>
    title: <what is delivered>
    task: <task type>
    domain: <domain>
    adds: [view:<view>, view:<view>.<metric>]
    reads: [model:<mart>]
    definitions:
      - term: <metric>
        means: <plain words, with who or what counts>
  - id: <other-short-name>
    title: <what is delivered>
    task: <task type>
    domain: <domain>
    adds: [work:<folder of the new work>]
    reads: [view:<view>.<metric>]
risks:
  - <what the reviewer should know>
questions:
  - ask: <what is not settled>
    to: requester
    about: [<short-name>]
"""
