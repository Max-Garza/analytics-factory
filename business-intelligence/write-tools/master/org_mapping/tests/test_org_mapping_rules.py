"""Tests for what the tool shows and saves."""

import pandas as pd
import pytest
from org_mapping_rules import (
    CODE,
    COLUMNS,
    SUCCESSOR,
    InvalidMappingError,
    editor_rows,
    ignored_rows,
    rows_to_save,
    successor_labels,
)

UNITS = pd.DataFrame(
    [
        ("D", "Delivery", "department", False, "Delivery"),
        ("OLD-2", "Old two", "team", True, "Delivery"),
        ("OLD-1", "Old one", "team", True, "Delivery"),
        ("NEW", "New", "team", False, "Delivery"),
    ],
    columns=["org_unit_code", "org_unit_name", "unit_type", "is_retired", "department_name"],
)


def saved(*rows: tuple[str, str]) -> pd.DataFrame:
    """Build a mapping file's content."""
    return pd.DataFrame(list(rows), columns=COLUMNS)


def test_only_active_teams_are_offered() -> None:
    """Departments and retired teams are not successors."""
    assert successor_labels(UNITS) == {"NEW": "NEW - New (Delivery)"}


def test_every_retired_team_is_listed_with_its_successor() -> None:
    """Unmapped teams are blank, and nothing is suggested."""
    rows = editor_rows(UNITS, saved(("OLD-2", "NEW")))

    assert rows[CODE].tolist() == ["OLD-1", "OLD-2"]
    assert rows[SUCCESSOR].tolist() == [None, "NEW - New (Delivery)"]


def test_no_retired_team_gives_no_rows() -> None:
    """A company that never reorganized."""
    assert editor_rows(UNITS[~UNITS["is_retired"]], saved()).empty


def test_save_keeps_mapped_units_in_order_and_drops_cleared_ones() -> None:
    """Blanking a successor removes the mapping."""
    rows = editor_rows(UNITS, saved(("OLD-1", "NEW"), ("OLD-2", "NEW")))
    rows.loc[1, SUCCESSOR] = None

    result = rows_to_save(rows, successor_labels(UNITS))

    assert result.to_dict("records") == [
        {"retired_org_unit_code": "OLD-1", "successor_org_unit_code": "NEW"}
    ]


def test_nothing_mapped_saves_only_the_header() -> None:
    """The file keeps its columns, which the pipeline needs."""
    result = rows_to_save(editor_rows(UNITS, saved()), successor_labels(UNITS))

    assert result.to_csv(index=False, lineterminator="\n") == ",".join(COLUMNS) + "\n"


def test_a_retired_successor_is_shown_and_refused() -> None:
    """A hand edit cannot be saved again unnoticed."""
    rows = editor_rows(UNITS, saved(("OLD-1", "OLD-2")))
    assert rows[SUCCESSOR].tolist()[0] == "OLD-2"

    with pytest.raises(InvalidMappingError, match="OLD-2, chosen for OLD-1"):
        rows_to_save(rows, successor_labels(UNITS))


def test_rows_a_save_would_drop_are_named() -> None:
    """Unknown units and repeats."""
    problems = ignored_rows(UNITS, saved(("NEW", "NEW"), ("OLD-1", "NEW"), ("OLD-1", "NEW")))

    assert problems == ["'NEW' is not a retired team", "'OLD-1' is listed more than once"]
