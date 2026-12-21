"""Dashboard template: figures to filter and read, never to edit.

Copy this folder, then replace the sample data and the summary with your own.
"""

import pandas as pd
import streamlit as st
from analytics_data.published import MissingDataError
from analytics_streamlit.session import load_once
from sample_dashboard import sample_rows, total_by_group


def load() -> pd.DataFrame:
    """Read everything the dashboard shows. Runs once per session.

    For real data, return marts instead: ``read_published("<mart>", published_dir())``.
    """
    return sample_rows()


def main() -> None:
    """Draw the page. Filtering works on the loaded rows, never by reading again."""
    st.title("Dashboard template")
    try:
        rows = load_once("rows", load)
    except MissingDataError as error:
        st.info(str(error))
        return
    groups = st.multiselect("Group", sorted(rows["group"].unique()))
    totals = total_by_group(rows, groups)
    st.bar_chart(totals, x="group", y="amount")
    st.dataframe(totals, hide_index=True)


main()
