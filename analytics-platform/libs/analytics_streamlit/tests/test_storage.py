"""Tests for saving app files."""

from pathlib import Path

import pandas as pd
import pytest
from analytics_streamlit.storage import FileChangedError, read_text, save_csv


def test_save_writes_unix_line_endings(tmp_path: Path) -> None:
    """The same bytes on every system, and no draft left behind."""
    path = tmp_path / "rows.csv"

    text = save_csv(path, pd.DataFrame({"a": ["x"], "b": [None]}), loaded="")

    assert path.read_bytes() == b"a,b\nx,\n"
    assert read_text(path) == text
    assert list(tmp_path.iterdir()) == [path]


def test_save_refuses_a_changed_file(tmp_path: Path) -> None:
    """Someone else's edit survives."""
    path = tmp_path / "rows.csv"
    path.write_bytes(b"a\nother\n")

    with pytest.raises(FileChangedError, match="Nothing was saved"):
        save_csv(path, pd.DataFrame({"a": ["mine"]}), loaded="a\n")

    assert path.read_bytes() == b"a\nother\n"
