"""Which record applied, and what was known."""

import pandas as pd
from analytics_data.history import in_force, whole_months


def day(text: str) -> pd.Timestamp:
    """A date."""
    return pd.Timestamp(text)


HISTORY = pd.DataFrame(
    [
        ("R1", "E1", day("2024-01-01"), day("2024-01-01"), "a"),
        ("R3", "E1", day("2024-03-01"), day("2024-04-15"), "c"),
        ("R2", "E1", day("2024-03-01"), day("2024-03-01"), "b"),
        ("R4", "E2", day("2024-06-01"), day("2024-05-01"), "d"),
    ],
    columns=["id", "employee_id", "effective_date", "entered_date", "value"],
)


def values(on: str, known_by: str | None = None) -> dict[str, str]:
    """Each person's value on a date."""
    found = in_force(HISTORY, "id", day(on), None if known_by is None else day(known_by))
    return dict(zip(found["employee_id"], found["value"], strict=True))


def test_later_entry_wins_on_one_day() -> None:
    """By ID, whatever order the rows are in."""
    assert values("2024-03-01") == {"E1": "c"}


def test_a_record_not_yet_entered_is_ignored() -> None:
    """The back-dated change is unknown until it is typed in."""
    assert values("2024-04-01", known_by="2024-04-01") == {"E1": "b"}
    assert values("2024-04-15", known_by="2024-04-15") == {"E1": "c"}


def test_entered_early_still_applies_only_from_its_date() -> None:
    """Someone with nothing in force yet is absent."""
    assert "E2" not in values("2024-05-31", known_by="2024-05-31")
    assert values("2024-06-01")["E2"] == "d"
    assert values("2023-12-31") == {}


def test_months_are_counted_when_complete() -> None:
    """A day short is a month short, and no date stays empty."""
    earlier = pd.Series([day("2024-01-15"), day("2024-01-01"), pd.NaT])

    months = whole_months(earlier, day("2024-07-14"))

    assert months.tolist()[:2] == [5, 6]
    assert pd.isna(months.iloc[2])
