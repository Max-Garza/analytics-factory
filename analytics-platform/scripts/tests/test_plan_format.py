"""Tests for reading a plan, without touching disk."""

import plan_format
import pytest
from plan_format import parse_plan, read_plan, to_data

PLAN = """\
summary: Two pieces
  of work.
reused:
  - {name: model:fct_orders, fit: fits, note: One row per order.}
work:
  - id: metrics
    title: Count orders
    task: apps
    domain: alpha
    adds: [view:sales, view:sales.count]
    reads: [model:fct_orders]
    definitions:
      - {term: Orders, means: Orders that were not cancelled.}
shared:
  - {name: model:other, issue: 4}
risks: [Small groups.]
questions:
  - {ask: Do refunds count?, to: requester}
"""


def problems(text: str) -> str:
    """Return the problems with a plan as one text."""
    return "\n".join(parse_plan(text)[1])


def test_complete_plan_is_read_and_written_back() -> None:
    """Later steps rely on the data surviving unchanged."""
    plan, found = parse_plan(PLAN)

    assert found == []
    assert plan.summary == "Two pieces of work."
    assert plan.work[0].adds == ("view:sales", "view:sales.count")
    assert plan.work[0].definitions[0].term == "Orders"
    assert plan.shared[0].issue == 4
    assert read_plan(to_data(plan)) == (plan, [])
    assert "blockers" not in to_data(plan)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "the plan is empty"),
        ("a: [", "invalid YAML"),
        ("- a", "the plan must be a mapping"),
        ("risks: [a]", "the plan: 'summary' is required"),
        (PLAN + "order: [metrics]\n", "'order' is not a field; use: summary"),
        (PLAN.replace("[Small groups.]", "Small groups."), "'risks' must be a list"),
        (PLAN.replace("[Small groups.]", "[3]"), "'risks' must be text, not '3'"),
        (PLAN.replace("[Small groups.]", "[Beware: small.]"), "put a text with a colon in quotes"),
        (PLAN.replace("issue: 4", "issue: four"), "shared 1: 'issue' must be an issue number"),
        (PLAN.replace("to: requester", "to: anyone"), "use one of: requester, code-owner"),
        (PLAN.replace("fit: fits", "fit: maybe"), "reused 1: 'fit' is 'maybe'"),
        (PLAN.replace("    domain: alpha\n", ""), "metrics: 'domain' is required"),
        (PLAN.replace("[model:fct_orders]", "[orders]"), "'orders' is not a name such as"),
        (PLAN.replace("name: model:other", "name: other"), "'other' is not a name such as"),
    ],
)
def test_mistakes_of_form_are_reported(text: str, expected: str) -> None:
    """Each names where it is and what to write instead."""
    assert expected in problems(text)


@pytest.mark.parametrize(
    ("unsafe", "expected"),
    [
        ("Ask @someone", "could notify someone"),
        ("Ask a@real.org", "only example addresses"),
        ("Hidden <!-- note -->", "hidden comment"),
        ("<details>", "markup or code"),
        ("See [this](page)", "markup or code"),
        ("```select 1```", "markup or code"),
        ("See https://example.com", "web address"),
        ("x" * 301, "301 characters"),
    ],
)
def test_text_that_must_not_be_published_is_refused(unsafe: str, expected: str) -> None:
    """The planner may repeat what a stranger wrote in a brief."""
    plan = to_data(parse_plan(PLAN)[0]) | {"questions": [{"ask": unsafe, "to": "requester"}]}

    [problem, *_] = read_plan(plan)[1]
    assert problem.startswith("questions 1: 'ask' ")
    assert expected in "\n".join(read_plan(plan)[1])


def test_the_reference_gives_the_limits() -> None:
    """A planner should not learn them from a rejected plan."""
    [text] = plan_format.build_plan_reference().values()

    assert "at most 300 characters" in text
    assert "in one line. At most 90 characters." in text
    assert f"near {plan_format.VISIBLE_WORDS} words" in text


def test_every_field_is_in_the_reference() -> None:
    """The planner knows the format only from there."""
    [text] = plan_format.build_plan_reference().values()

    for group in (plan_format.PLAN_FIELDS, plan_format.WORK_FIELDS, plan_format.REUSED_FIELDS):
        for item in group:
            assert f"| `{item.name}` | {'yes' if item.required else ''} |" in text
