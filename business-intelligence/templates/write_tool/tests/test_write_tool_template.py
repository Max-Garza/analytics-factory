"""The write tool template saves only when asked."""

from pathlib import Path

import pandas as pd
import pytest
from sample_write_tool import rows_to_save
from streamlit.testing.v1 import AppTest

APP = Path(__file__).parents[1] / "app.py"


def test_rows_without_a_code_are_dropped() -> None:
    """Half-added rows never reach the file."""
    edited = pd.DataFrame({"code": ["B", None, " ", "A"], "label": ["b", "x", "y", "a"]})

    assert rows_to_save(edited)["code"].tolist() == ["A", "B"]


def test_saves_on_the_button_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Opening the page writes nothing; Save writes the whole table."""
    monkeypatch.setenv("ANALYTICS_PUBLISHED", str(tmp_path / "published"))
    saved = tmp_path / "write_tool_template.csv"
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not saved.exists()

    at.button[0].click().run()

    assert not at.exception
    assert saved.read_text(encoding="utf-8") == "code,label\nA,First\nB,Second\n"
