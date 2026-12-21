"""On a real build, the dashboard's arithmetic must equal Cube's own measures."""

from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest
from attrition_rates import QUERY, VIEW, select, to_frame, trailing
from streamlit.testing.v1 import AppTest

APP = Path(__file__).parents[1] / "app.py"
CUBE_NAMES = {"department": "department_name", "level": "job_level", "location": "location_name"}


def test_windows_and_filters_match_cube(cube_query: Callable[[dict], list[dict]]) -> None:
    """The whole company, one department and a small group, at several dates."""
    data = to_frame(cube_query(QUERY))
    months = sorted(data["month"].unique())
    smallest = data.groupby(["department", "level", "location"])["headcount"].sum().idxmin()
    filters = [
        {},
        {"department": [data["department"].iloc[0]]},
        dict(zip(CUBE_NAMES, ([value] for value in smallest), strict=True)),
    ]
    measures = ("exits", "headcount", "attrition_rate", "voluntary_attrition_rate")

    compared = 0
    for chosen in filters:
        figures = trailing(select(data, chosen), months).set_index("month")
        for end in (months[11], months[30], months[-1]):
            start = pd.Timestamp(end) - pd.DateOffset(months=11)
            last_day = pd.Timestamp(end) + pd.offsets.MonthEnd(0)
            served = cube_query(
                {
                    "measures": [f"{VIEW}.{name}" for name in measures],
                    "timeDimensions": [
                        {
                            "dimension": f"{VIEW}.month",
                            "dateRange": [f"{start:%Y-%m-%d}", f"{last_day:%Y-%m-%d}"],
                        }
                    ],
                    "filters": [
                        {
                            "member": f"{VIEW}.{CUBE_NAMES[column]}",
                            "operator": "equals",
                            "values": values,
                        }
                        for column, values in chosen.items()
                    ],
                }
            )[0]
            mine = figures.loc[end]
            if served[f"{VIEW}.headcount"] is None:
                assert pd.isna(mine["rate"])
                continue
            expected = [float(served[f"{VIEW}.{name}"] or 0) for name in measures]
            columns = ["exits", "headcount", "rate", "voluntary_rate"]
            assert mine[columns].tolist() == pytest.approx(expected), (chosen, end)
            compared += 1
    assert compared >= 6


def test_page_draws_on_the_served_data(cube_query: Callable[[dict], list[dict]]) -> None:
    """``cube_query`` skips the test without Cube; the page finds it the same way."""
    at = AppTest.from_file(str(APP), default_timeout=60).run()

    assert not at.exception
    assert len(at.metric) == 4
    assert not at.info
