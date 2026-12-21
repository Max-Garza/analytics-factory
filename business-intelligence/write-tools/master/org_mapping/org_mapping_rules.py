"""What the org mapping tool shows and what it saves, as pure functions.

``units`` is the org unit dimension; ``saved`` holds the mapping file's two columns.
"""

from collections.abc import Mapping

import pandas as pd
from analytics_streamlit.storage import SaveError

COLUMNS = ["retired_org_unit_code", "successor_org_unit_code"]
CODE, NAME, DEPARTMENT, SUCCESSOR = "Retired code", "Team", "Department", "Successor"


class InvalidMappingError(SaveError):
    """Raised when a successor is not an active team."""


def retired_teams(units: pd.DataFrame) -> pd.DataFrame:
    """Return the teams that no longer exist, ordered by code."""
    retired = units[(units["unit_type"] == "team") & units["is_retired"]]
    return retired.sort_values("org_unit_code", ignore_index=True)


def successor_labels(units: pd.DataFrame) -> dict[str, str]:
    """Return how each active team is offered as a successor, by code."""
    active = units[(units["unit_type"] == "team") & ~units["is_retired"]]
    return {
        team.org_unit_code: (
            f"{team.org_unit_code} - {team.org_unit_name} ({team.department_name})"
        )
        for team in active.sort_values("org_unit_code").itertuples()
    }


def editor_rows(units: pd.DataFrame, saved: pd.DataFrame) -> pd.DataFrame:
    """List every retired team with its saved successor.

    Args:
        units: Org unit dimension.
        saved: Current mapping. Of two rows for one unit, the later counts.

    Returns:
        One row per retired team. A saved successor that is not an active team is shown as
        its bare code, so that it is seen and corrected.
    """
    teams = retired_teams(units)
    labels = successor_labels(units)
    mapped = dict(saved[COLUMNS].dropna().itertuples(index=False, name=None))
    successors = [mapped.get(code) for code in teams["org_unit_code"]]
    return pd.DataFrame(
        {
            CODE: teams["org_unit_code"],
            NAME: teams["org_unit_name"],
            DEPARTMENT: teams["department_name"],
            SUCCESSOR: pd.Series([labels.get(code, code) for code in successors], dtype=object),
        }
    )


def ignored_rows(units: pd.DataFrame, saved: pd.DataFrame) -> list[str]:
    """Describe the saved rows that the table cannot show and a save would drop."""
    retired = set(retired_teams(units)["org_unit_code"])
    codes = saved["retired_org_unit_code"].fillna("")
    unknown = [f"'{code}' is not a retired team" for code in codes[~codes.isin(retired)]]
    repeated = codes[codes.isin(retired) & codes.duplicated()]
    return unknown + [f"'{code}' is listed more than once" for code in repeated.unique()]


def rows_to_save(edited: pd.DataFrame, labels: Mapping[str, str]) -> pd.DataFrame:
    """Turn the edited table into the mapping file's rows.

    Args:
        edited: The table as edited. A blank successor means no mapping.
        labels: Label of each active team, by code.

    Returns:
        One row per mapped unit, ordered by retired code.

    Raises:
        InvalidMappingError: If a successor is not one of the active teams.
    """
    codes = {label: code for code, label in labels.items()}
    rows = []
    for retired, successor in zip(edited[CODE], edited[SUCCESSOR], strict=True):
        if pd.isna(successor) or successor == "":
            continue
        if successor not in codes:
            raise InvalidMappingError(
                f"Nothing was saved: {successor}, chosen for {retired}, is not an active team."
            )
        rows.append((retired, codes[successor]))
    return pd.DataFrame(sorted(rows), columns=COLUMNS)
