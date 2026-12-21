"""Write tool: record which active team replaced each retired one.

Run from the repository root:
``uv run python -m streamlit run business-intelligence/write-tools/master/org_mapping/app.py``
"""

import os
from io import StringIO
from pathlib import Path

import pandas as pd
import streamlit as st
from analytics_core import find_repo_root
from analytics_data.published import MissingDataError, published_dir, read_published
from analytics_streamlit.session import bulk_editor, load_once
from analytics_streamlit.storage import read_text, save_csv
from org_mapping_rules import (
    CODE,
    COLUMNS,
    DEPARTMENT,
    NAME,
    SUCCESSOR,
    editor_rows,
    ignored_rows,
    rows_to_save,
    successor_labels,
)

# Lets tests save somewhere else.
MAPPING_VARIABLE = "ANALYTICS_ORG_MAPPING"


def mapping_file() -> Path:
    """The tracked file that the pipeline loads."""
    if path := os.environ.get(MAPPING_VARIABLE):
        return Path(path)
    seeds = find_repo_root(Path(__file__)) / "data-modeling" / "seeds"
    return seeds / "master" / "org_unit_successor.csv"


def parse(text: str) -> pd.DataFrame:
    """Read the mapping file's content; an empty or missing file maps nothing."""
    if not text.strip():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(StringIO(text), dtype="string")


def load() -> dict:
    """Read the org units and the mapping, once per session."""
    units = read_published("dim_org_unit", published_dir())
    text = read_text(mapping_file())
    return {"units": units, "text": text, "saved": parse(text)}


def main() -> None:
    """Draw the page. Nothing is written until Save is pressed."""
    st.set_page_config(page_title="Org unit successors", layout="wide")
    st.title("Org unit successors")
    st.caption(
        "Choose the team that replaced each retired one. Records dated after a team was "
        "retired are then counted under its successor."
    )
    try:
        state = load_once("state", load)
    except MissingDataError as error:
        st.info(str(error))
        return
    units = state["units"]
    labels = successor_labels(units)
    rows = editor_rows(units, state["saved"])
    if rows.empty:
        st.info("No team has been retired.")
        return
    if problems := ignored_rows(units, state["saved"]):
        st.warning("Saving will correct the mapping file: " + "; ".join(problems) + ".")

    def save(edited: pd.DataFrame) -> str:
        mapping = rows_to_save(edited, labels)
        state["text"] = save_csv(mapping_file(), mapping, state["text"])
        state["saved"] = mapping
        return (
            f"Saved {len(mapping)} of {len(edited)} successors. Run the pipeline to apply "
            "them, and open a pull request to share them."
        )

    # A successor that is no longer valid stays selectable, so that it shows until changed.
    stale = [value for value in rows[SUCCESSOR].dropna() if value not in labels.values()]
    bulk_editor(
        rows,
        key="mapping",
        save=save,
        num_rows="fixed",
        disabled=[CODE, NAME, DEPARTMENT],
        column_config={
            SUCCESSOR: st.column_config.SelectboxColumn(
                options=[*labels.values(), *stale], width="large"
            )
        },
    )


main()
