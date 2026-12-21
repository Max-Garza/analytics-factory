"""The dashboard template renders and filters."""

from pathlib import Path

from sample_dashboard import sample_rows, total_by_group
from streamlit.testing.v1 import AppTest

APP = Path(__file__).parents[1] / "app.py"


def test_no_choice_means_every_group() -> None:
    """An empty filter hides nothing."""
    assert total_by_group(sample_rows(), [])["amount"].tolist() == [7, 5]
    assert total_by_group(sample_rows(), ["South"])["amount"].tolist() == [5]


def test_filter_redraws_the_totals() -> None:
    """The page runs without a browser."""
    at = AppTest.from_file(str(APP), default_timeout=60).run()

    at.multiselect[0].select("South").run()

    assert not at.exception
    assert at.dataframe[0].value["group"].tolist() == ["South"]
