"""Write tool template: edit a small table of master data and save it in one step.

Copy this folder, then replace the sample rows and the file they are saved to.
"""

from io import StringIO
from pathlib import Path

import pandas as pd
import streamlit as st
from analytics_data.published import published_dir
from analytics_streamlit.session import bulk_editor, load_once
from analytics_streamlit.storage import read_text, save_csv
from sample_write_tool import rows_to_save, sample_rows


def target() -> Path:
    """The file the tool writes: here, an ignored one beside the published data."""
    return published_dir().parent / "write_tool_template.csv"


def load() -> dict:
    """Read the saved rows once per session, with the text a save will be checked against."""
    text = read_text(target())
    rows = pd.read_csv(StringIO(text), dtype="string") if text else sample_rows()
    return {"text": text, "rows": rows}


def main() -> None:
    """Draw the page. Nothing is written until Save is pressed."""
    st.title("Write tool template")
    state = load_once("state", load)

    def save(edited: pd.DataFrame) -> str:
        rows = rows_to_save(edited)
        target().parent.mkdir(parents=True, exist_ok=True)
        state["text"] = save_csv(target(), rows, state["text"])
        state["rows"] = rows
        return f"Saved {len(rows)} row(s) to {target().name}."

    bulk_editor(state["rows"], key="edit", save=save, num_rows="dynamic")


main()
