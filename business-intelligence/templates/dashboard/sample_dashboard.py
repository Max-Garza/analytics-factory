"""The dashboard template's decisions, as pure functions on made-up rows."""

from collections.abc import Collection

import pandas as pd


def sample_rows() -> pd.DataFrame:
    """Return made-up rows to start from."""
    return pd.DataFrame({"group": ["North", "North", "South"], "amount": [3, 4, 5]})


def total_by_group(rows: pd.DataFrame, groups: Collection[str]) -> pd.DataFrame:
    """Add up the amounts of each chosen group; choosing none means all."""
    chosen = rows[rows["group"].isin(groups)] if groups else rows
    return chosen.groupby("group", as_index=False)["amount"].sum()
