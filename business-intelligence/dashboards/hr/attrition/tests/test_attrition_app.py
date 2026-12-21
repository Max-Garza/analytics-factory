"""The page, with a stand-in for Cube."""

from pathlib import Path

import pandas as pd
import pytest
from analytics_data import cube
from streamlit.testing.v1 import AppTest

APP = Path(__file__).parents[1] / "app.py"


def rows() -> list[dict]:
    """A year and two months for two departments."""
    return [
        {
            "workforce_overview.month.month": f"{month:%Y-%m-%d}T00:00:00.000",
            "workforce_overview.department_name": department,
            "workforce_overview.job_level": 1,
            "workforce_overview.location_name": "Here",
            "workforce_overview.headcount": headcount,
            "workforce_overview.exits": 1,
            "workforce_overview.voluntary_exits": 1,
            "workforce_overview.involuntary_exits": 0,
        }
        for month in pd.date_range("2024-01-01", periods=14, freq="MS")
        for department, headcount in (("A", 10), ("B", 30))
    ]


@pytest.fixture
def queries(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Answer in place of Cube and record what was asked."""
    asked: list[dict] = []

    def answer(url: str, query: dict) -> list[dict]:
        asked.append(query)
        return rows()

    monkeypatch.setattr(cube, "load", answer)
    return asked


def open_dashboard() -> AppTest:
    """Start a session."""
    return AppTest.from_file(str(APP), default_timeout=60).run()


def shown(at: AppTest) -> dict[str, str]:
    """The headline figures by label."""
    return {metric.label: metric.value for metric in at.metric}


def test_filtering_does_not_ask_cube_again(queries: list[dict]) -> None:
    """One query, whatever is chosen."""
    at = open_dashboard()
    assert shown(at)["Voluntary rate"] == "60.0%"

    at.multiselect(key="department").select("A").run()

    assert not at.exception
    assert shown(at)["Voluntary rate"] == "120.0%"
    assert shown(at)["Average headcount"] == "10"
    assert len(queries) == 1


def test_cube_not_running_says_how_to_start_it_and_reloading_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The failure is not kept."""

    def refuse(url: str, query: dict) -> list[dict]:
        raise cube.CubeError("cannot reach Cube")

    monkeypatch.setattr(cube, "load", refuse)
    at = open_dashboard()
    assert "pipeline.py serve" in at.info[0].value

    monkeypatch.setattr(cube, "load", lambda url, query: rows())

    assert shown(at.run())["Exits, 12 months"] == "24"
