"""The tool's page, over temporary files."""

from pathlib import Path

import duckdb
import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).parents[1] / "app.py"
HEADER = "retired_org_unit_code,successor_org_unit_code\n"


@pytest.fixture
def mapping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the tool at a small published dimension and a mapping file of its own."""
    published = tmp_path / "published"
    published.mkdir()
    duckdb.sql(
        """
        select * from (values
            ('OLD', 'Old', 'team', true, 'Delivery'),
            ('NEW', 'New', 'team', false, 'Delivery')
        ) as units (org_unit_code, org_unit_name, unit_type, is_retired, department_name)
        """
    ).write_parquet(str(published / "dim_org_unit.parquet"))
    path = tmp_path / "mapping.csv"
    path.write_bytes(f"{HEADER}OLD,NEW\n".encode())
    monkeypatch.setenv("ANALYTICS_PUBLISHED", str(published))
    monkeypatch.setenv("ANALYTICS_ORG_MAPPING", str(path))
    return path


def open_tool() -> AppTest:
    """Start a session."""
    return AppTest.from_file(str(APP), default_timeout=60).run()


def test_lists_retired_teams_without_writing(mapping: Path) -> None:
    """Opening the tool changes nothing."""
    before = mapping.read_bytes()

    at = open_tool()

    assert not at.exception
    assert at.data_editor[0].value["Retired code"].tolist() == ["OLD"]
    assert mapping.read_bytes() == before


def test_save_writes_and_says_what_happens_next(mapping: Path) -> None:
    """The message explains how the change reaches the data and other people."""
    at = open_tool()

    at.button[0].click().run()

    assert not at.exception
    assert mapping.read_text(encoding="utf-8") == f"{HEADER}OLD,NEW\n"
    assert "pipeline" in at.success[0].value and "pull request" in at.success[0].value


def test_a_file_changed_underneath_is_not_overwritten(mapping: Path) -> None:
    """Someone else's edit survives."""
    at = open_tool()
    mapping.write_bytes(HEADER.encode())

    at.button[0].click().run()

    assert "Nothing was saved" in at.error[0].value
    assert mapping.read_bytes() == HEADER.encode()


def test_rows_to_be_dropped_are_warned_about(mapping: Path) -> None:
    """A code that is not a retired team."""
    mapping.write_bytes(f"{HEADER}GONE,NEW\n".encode())

    assert "'GONE' is not a retired team" in open_tool().warning[0].value


def test_nothing_published_offers_no_editing(
    mapping: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fresh repository is told what to do."""
    monkeypatch.setenv("ANALYTICS_PUBLISHED", str(tmp_path / "nothing"))

    at = open_tool()

    assert "run the pipeline" in at.info[0].value
    assert not at.button
