"""The samples are well formed. Their names are not checked, as real work may overtake them."""

from pathlib import Path

import pytest
from analytics_core import find_repo_root
from brief_format import validate_brief
from briefs import read_registry
from plan_format import parse_plan
from request_issue import needs_clarification

FOLDER = Path(__file__).parents[1]
BRIEFS = {path.stem: path for path in sorted((FOLDER / "briefs").glob("*.md"))}
EXPECTED = sorted((FOLDER / "expected").glob("*.yml"))
# Briefs as they read once a vague request is settled, for walking the request journeys.
CLARIFIED = sorted((FOLDER / "clarified").glob("*.md"))
REFUSED = "refused: needs-clarification\n"


@pytest.mark.parametrize("name", BRIEFS)
def test_every_brief_is_valid(name: str) -> None:
    """Only a request that must be refused is too vague to plan."""
    registry = read_registry(find_repo_root(Path(__file__)))
    brief, problems = validate_brief(BRIEFS[name].read_text(encoding="utf-8"), registry)
    expected = (FOLDER / "expected" / f"{name}.yml").read_text(encoding="utf-8")

    assert problems == []
    assert needs_clarification(brief) == (expected == REFUSED)


@pytest.mark.parametrize("path", CLARIFIED, ids=lambda path: path.stem)
def test_every_clarified_brief_can_be_planned(path: Path) -> None:
    """Each settles a sample that is too vague to plan."""
    registry = read_registry(find_repo_root(Path(__file__)))
    brief, problems = validate_brief(path.read_text(encoding="utf-8"), registry)

    assert problems == [] and not needs_clarification(brief)
    assert (FOLDER / "expected" / f"{path.stem}.yml").read_text(encoding="utf-8") == REFUSED


@pytest.mark.parametrize("path", EXPECTED, ids=lambda path: path.stem)
def test_every_expected_plan_is_well_formed(path: Path) -> None:
    """Each belongs to a request and can be read."""
    text = path.read_text(encoding="utf-8")

    assert path.name.partition(".")[0] in BRIEFS
    assert text == REFUSED or parse_plan(text)[1] == []


def test_the_readme_lists_every_request() -> None:
    """It says what each one tests."""
    readme = (FOLDER / "README.md").read_text(encoding="utf-8")

    assert [name for name in BRIEFS if f"| `{name}` |" not in readme] == []
