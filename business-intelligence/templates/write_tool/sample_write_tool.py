"""The write tool template's decisions, as pure functions on made-up rows."""

import pandas as pd


def sample_rows() -> pd.DataFrame:
    """Return made-up rows to start from."""
    return pd.DataFrame({"code": ["A", "B"], "label": ["First", "Second"]}, dtype="string")


def rows_to_save(edited: pd.DataFrame) -> pd.DataFrame:
    """Drop rows without a code and order the rest, so that saved files compare cleanly."""
    coded = edited[edited["code"].fillna("").str.strip() != ""]
    return coded.sort_values("code", ignore_index=True)
