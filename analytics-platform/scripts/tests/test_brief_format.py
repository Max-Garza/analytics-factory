"""Tests for the brief format, without touching disk."""

import re

import brief_format
import pytest
from brief_format import CORE, TYPES, build_references, build_template, parse_brief, validate_brief
from registry import Registry, parse_registry

QUESTION, LIST = TYPES[0], TYPES[2]


@pytest.fixture
def registry(snapshot: dict[str, str]) -> Registry:
    """The made-up repository's registry, with the domains ``master`` and ``alpha``."""
    return parse_registry(snapshot)[0]


def make_brief(*types: brief_format.RequestType, **changes: str | None) -> str:
    """Write a valid brief of some types.

    Args:
        types: Request types to name and answer.
        changes: Replacement text by heading, with ``_`` for a space. None leaves the section out.
    """
    types = types or (QUESTION,)
    texts = {section.heading: "An answer." for section in CORE}
    texts |= {
        "Requester": "Name: Riley Sample\nEmail: riley@example.com",
        "Request types": "\n".join(f"- {kind.name}" for kind in types),
        "Business area": "- alpha",
        "Deadline": "2027-01-29\nThe board meets that day.",
    }
    texts |= {section.heading: "An answer." for kind in types for section in kind.sections()}
    texts |= {heading.replace("_", " "): text for heading, text in changes.items()}
    parts = [f"## {heading}\n{text}" for heading, text in texts.items() if text is not None]
    return "\n\n".join(["# Why are people leaving?", *parts]) + "\n"


def problems(text: str, registry: Registry) -> str:
    """Return a brief's problems, one per line."""
    return "\n".join(validate_brief(text, registry)[1])


def test_definitions_are_consistent() -> None:
    """Each type asks two to four questions, and no two sections share a heading."""
    assert len(TYPES) == 7
    assert all(2 <= len(kind.questions) <= 4 for kind in TYPES)
    headings = [section.heading for section in CORE]
    headings += [section.heading for kind in TYPES for section in kind.sections()]
    assert len(headings) == len(set(headings))


@pytest.mark.parametrize("kind", TYPES, ids=lambda kind: kind.name)
def test_each_type_can_be_valid(kind: brief_format.RequestType, registry: Registry) -> None:
    """A brief that answers everything has no problems and no gaps."""
    brief, found = validate_brief(make_brief(kind), registry)

    assert found == []
    assert brief.title == "Why are people leaving?"
    assert brief.types() == (kind,)
    assert brief.domains() == ("alpha",)
    assert brief.unknowns() == {}


def test_windows_text_reads_the_same(registry: Registry) -> None:
    """A byte order mark and CRLF line endings are not part of the content."""
    text = make_brief()
    windows = "\ufeff" + text.replace("\n", "\r\n")

    assert validate_brief(windows, registry) == (parse_brief(text)[0], [])


def test_types_combine(registry: Registry) -> None:
    """Both types' sections are needed, and enough."""
    assert problems(make_brief(QUESTION, LIST), registry) == ""

    missing = LIST.sections()[1].heading
    text = make_brief(QUESTION, LIST, **{missing: None})
    assert problems(text, registry) == f"'{missing}' is missing"


@pytest.mark.parametrize("text", ["", "\n  \n", "\ufeff"])
def test_empty_file(text: str, registry: Registry) -> None:
    """One readable message, not one per section."""
    assert problems(text, registry) == "the brief is empty"


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"Time_period": None}, "'Time period' is missing"),
        ({"Why_it_matters": None}, "'Why it matters' is missing"),
        ({"If_it_is_wrong": None}, "'If it is wrong' is missing"),
        ({"Time_period": ""}, "'Time period' is empty"),
        ({"Task_folders": "- reports"}, "'Task folders' is not a section"),
        ({"Get a list: use": "x"}, "'Get a list: use' belongs to 'Get a list'"),
        ({"Request_types": "- Build a model"}, "use one or more of: Answer a question, Track"),
        ({"Request_types": "- Answer a question\n- Answer a question"}, "is listed twice"),
        ({"Time_period": "Unknown"}, "'Time period' is unknown without a reason"),
        ({"Time_period": "Unknown:"}, "'Time period' is unknown without a reason"),
        ({"Time_period": "unknown, asked"}, "'Time period' is unknown without a reason"),
        ({"Time_period": "Not known: which year"}, "has no answer besides 'Not known:'"),
        ({"Time_period": "2026. Not known:"}, "a 'Not known:' that does not say what"),
        ({"Requester": "Name:"}, "a name or an email address is required"),
        ({"Requester": "Name: Unknown\nEmail: unknown"}, "a name or an email address is required"),
        ({"Requester": "Unknown: would not say"}, "'Requester' cannot be unknown"),
        ({"Requester": "Contact: Head of People"}, "a name or an email address is required"),
        ({"Requester": "Name: Riley\nContact: unknown"}, "a 'Contact:' without one"),
        ({"Requester": "Name: Riley\nContact:"}, "a 'Contact:' without one"),
        ({"Requester": "Name: Riley\nNot known:"}, "a 'Not known:' that does not say what"),
        ({"Requester": "Riley Sample"}, "a line that is not 'Name:'"),
        ({"Requester": "Email: riley"}, "'riley' is not an email address"),
        ({"Business_area": "- payroll"}, "one of: master (Master data), alpha (Alpha)"),
        ({"Business_area": "- alpha\n- alpha"}, "is listed twice"),
        ({"Deadline": "end of next month"}, "must be a real date"),
        ({"Deadline": "2027-02-30"}, "must be a real date"),
        ({"Deadline": "20270129"}, "must be a real date"),
        ({"Requester": "Email: riley@corp.test"}, "'Requester' contains the address"),
        ({"What_is_needed": "Ask kim@corp.test."}, "'What is needed' contains the address"),
        ({"What_is_needed": "Ask kim@example.com.corp.test"}, "contains the address"),
        ({"What_is_needed": "Ask @someone"}, "'What is needed' contains '@someone'"),
        ({"What_is_needed": "kim@example.com@someone"}, "contains '@someone'"),
        ({"What_is_needed": "<!-- quiet -->"}, "'What is needed' contains a hidden comment"),
    ],
)
def test_problems_are_named(changes: dict, expected: str, registry: Registry) -> None:
    """Each mistake is reported with where it is."""
    assert expected in problems(make_brief(**changes), registry)


def test_repeated_section_and_stray_text(registry: Registry) -> None:
    """Text that would be lost or merged is reported."""
    text = make_brief().replace("## Requester", "Hello.\n\n## Requester") + "\n## Deadline\nNo.\n"

    found = problems(text, registry)

    assert "'Deadline' appears more than once" in found
    assert "text before the first section" in found


@pytest.mark.parametrize("title", ["", "# ", "# Unknown", "# Ask @someone"])
def test_title_is_required_and_checked(title: str, registry: Registry) -> None:
    """It becomes the issue's title."""
    text = make_brief().replace("# Why are people leaving?", title)

    assert "title" in problems(text, registry)


def test_every_problem_is_reported_at_once(registry: Registry) -> None:
    """A maintainer can fix a brief in one pass."""
    found = problems(make_brief(Deadline="", Task_folders="x"), registry)

    assert "'Deadline' is empty" in found
    assert "'Task folders' is not a section" in found


@pytest.mark.parametrize("heading", [section.heading for section in CORE if section != CORE[0]])
def test_any_section_but_the_requester_can_be_unknown(heading: str, registry: Registry) -> None:
    """The reason is kept, and is a gap instead of a problem."""
    changes = {heading: "Unknown: must ask\ntheir manager"}
    if heading == brief_format.REQUEST_TYPES:
        changes |= {section.heading: None for section in QUESTION.sections()}

    brief, found = validate_brief(make_brief(**changes), registry)

    assert found == []
    assert brief.unknowns() == {heading: "must ask their manager"}


@pytest.mark.parametrize(
    "text",
    [
        "2026. Not known: full years; which month",
        "2026.\n\nNot known yet:\n- full years\n- which month",
    ],
)
def test_partly_known_sections_are_gaps(text: str, registry: Registry) -> None:
    """They are answered, so not unknown, but what is missing is kept."""
    brief, found = validate_brief(make_brief(Time_period=text), registry)

    assert found == []
    assert brief.unknowns() == {}
    assert brief.partial_gaps() == {"Time period": "full years; which month"}


def test_a_listed_unknown_counts(registry: Registry) -> None:
    """Sections that are lists may put the unknown in a bullet."""
    brief, found = validate_brief(make_brief(Business_area="- Unknown: unsure"), registry)

    assert found == []
    assert brief.unknowns() == {"Business area": "unsure"}
    assert brief.domains() == ()


@pytest.mark.parametrize("requester", ["Name: Riley Sample", "Email: riley@Example.org"])
def test_a_name_or_an_address_is_enough(requester: str, registry: Registry) -> None:
    """Either identifies the requester."""
    assert problems(make_brief(Requester=requester), registry) == ""


def test_who_can_answer_is_optional(registry: Registry) -> None:
    """A request passed on can name who to ask, or say that nobody knows."""
    named = make_brief(Requester="Name: Riley Sample\nContact: Head of People")
    brief, found = validate_brief(
        make_brief(Requester="Name: Riley Sample\nNot known: who can answer questions"), registry
    )

    assert problems(named, registry) == ""
    assert found == []
    assert brief.partial_gaps() == {"Requester": "who can answer questions"}


@pytest.mark.parametrize("deadline", ["No deadline", "no deadline.", "2001-01-01"])
def test_accepted_deadlines(deadline: str, registry: Registry) -> None:
    """A past date is fine: a brief must not become invalid with time."""
    assert problems(make_brief(Deadline=deadline), registry) == ""


def test_assumptions_are_optional_text(registry: Registry) -> None:
    """They are the one section that may be left out."""
    assert problems(make_brief(Assumptions_confirmed="- Both kinds of exit."), registry) == ""


def test_references_leave_out_owners(registry: Registry) -> None:
    """The skill is shared outside the repository."""
    references = build_references(registry)
    text = "".join(references.values())

    assert "- **Alpha** (`alpha`): The first domain." in references[brief_format.BUSINESS_AREAS]
    owners = [*registry.platform_owners]
    for domain in registry.domains.values():
        owners += domain.code_owners
        owners += [part for item in domain.business_owners for part in (item.name, item.email)]
    assert owners
    assert not [owner for owner in owners if owner in text]


def test_the_template_is_valid_once_filled_in(registry: Registry) -> None:
    """What the skill copies is what the validator accepts."""
    assert build_template().rstrip() in build_references(registry)[brief_format.FORMAT_REFERENCE]
    head, _, tail = build_template().partition("## <request type>: <topic>\n<answer>")
    answers = "\n\n".join(f"## {section.heading}\n<answer>" for section in QUESTION.sections())
    text = head + answers + tail
    for placeholder, value in (
        ("<request type>", QUESTION.name),
        ("<identifier>", "alpha"),
        ("<fictional address at example.com>", "riley@example.com"),
        ("<YYYY-MM-DD, or No deadline>", "2027-01-29"),
    ):
        assert placeholder in text
        text = text.replace(placeholder, value)

    assert problems(re.sub(r"<[^>]*>", "Filled in", text), registry) == ""
