"""Attrition dashboard: trailing 12-month rates from Cube.

Start Cube first with ``uv run python analytics-platform/scripts/pipeline.py serve``, then run
``uv run python -m streamlit run business-intelligence/dashboards/hr/attrition/app.py``
"""

import pandas as pd
import streamlit as st
from analytics_data import cube
from analytics_streamlit.session import load_once
from attrition_charts import comparison, trend
from attrition_rates import QUERY, TooManyRowsError, breakdown, select, to_frame, trailing

LABELS = {"department": "Department", "level": "Job level", "location": "Location"}


def load() -> pd.DataFrame:
    """Ask Cube for every month once per session."""
    return to_frame(cube.load(cube.server_url(), QUERY))


def percent(value: float) -> str:
    """Show a rate, or a dash where there is none."""
    return "–" if pd.isna(value) else f"{value:.1%}"


def main() -> None:
    """Draw the page. Filtering works on the loaded rows, never by asking Cube again."""
    st.set_page_config(page_title="Attrition", layout="wide")
    st.title("Attrition")
    try:
        data = load_once("rows", load)
    except (cube.CubeError, TooManyRowsError) as error:
        st.info(
            "Cube did not answer. Start it with "
            "`uv run python analytics-platform/scripts/pipeline.py serve`, then reload this page."
        )
        st.caption(str(error))
        return
    months = sorted(data["month"].unique())
    if len(months) < 12:
        st.info("A trailing 12-month rate needs a year of data.")
        return

    *filters, last = st.columns(len(LABELS) + 1)
    chosen = {
        column: box.multiselect(label, sorted(data[column].unique()), key=column)
        for box, (column, label) in zip(filters, LABELS.items(), strict=True)
    }
    end = last.selectbox(
        "12 months to",
        months[11:][::-1],
        format_func=lambda month: pd.Timestamp(month).strftime("%B %Y"),
    )

    rows = select(data, chosen)
    figures = trailing(rows, months)
    now = figures[figures["month"] == end].iloc[0]
    tiles = st.columns(4)
    tiles[0].metric("Voluntary rate", percent(now["voluntary_rate"]))
    tiles[1].metric("Involuntary rate", percent(now["involuntary_rate"]))
    tiles[2].metric("Exits, 12 months", "–" if pd.isna(now["exits"]) else f"{now['exits']:.0f}")
    tiles[3].metric(
        "Average headcount",
        "–" if pd.isna(now["headcount"]) else f"{now['headcount']:,.0f}",
    )
    if pd.isna(now["rate"]):
        st.info("No one matches these filters in the 12 months chosen.")

    theme = "dark" if st.context.theme.type == "dark" else "light"
    st.subheader("Trend")
    st.altair_chart(trend(figures, theme), width="stretch")

    st.subheader("Where it is highest")
    groups = {column: breakdown(rows, column, end, months) for column in LABELS}
    top = max((frame["rate"].max() for frame in groups.values() if len(frame)), default=0) or 0.01
    for box, (column, label) in zip(st.columns(len(LABELS)), LABELS.items(), strict=True):
        box.altair_chart(
            comparison(groups[column], column, label, float(top), theme), width="stretch"
        )

    with st.expander("Figures as tables"):
        shown = {
            "exits": st.column_config.NumberColumn("Exits", format="%.0f"),
            "voluntary": st.column_config.NumberColumn("Voluntary", format="%.0f"),
            "involuntary": st.column_config.NumberColumn("Involuntary", format="%.0f"),
            "headcount": st.column_config.NumberColumn("Average headcount", format="%.0f"),
            "rate": st.column_config.NumberColumn("Rate", format="percent"),
            "voluntary_rate": st.column_config.NumberColumn("Voluntary rate", format="percent"),
            "involuntary_rate": st.column_config.NumberColumn("Involuntary rate", format="percent"),
            "month": st.column_config.DateColumn("12 months to", format="MMM YYYY"),
        }
        st.dataframe(figures, hide_index=True, column_config=shown)
        for column, label in LABELS.items():
            st.dataframe(
                groups[column],
                hide_index=True,
                column_config={**shown, column: label},
            )


main()
