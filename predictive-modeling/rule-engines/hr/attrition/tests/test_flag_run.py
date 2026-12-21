"""The command's failures."""

from pathlib import Path

import duckdb
import pytest
from flag_run import main


def publish(folder: Path, name: str, sql: str) -> None:
    """Write one mart."""
    folder.mkdir(exist_ok=True)
    duckdb.sql(sql).write_parquet(str(folder / f"{name}.parquet"))


@pytest.fixture
def published(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A calendar only."""
    folder = tmp_path / "published"
    publish(folder, "dim_date", "select unnest([date '2024-01-01', date '2024-12-31']) as date_day")
    monkeypatch.setenv("ANALYTICS_PUBLISHED", str(folder))
    return folder


def test_date_outside_the_data_writes_nothing(
    published: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The range is named."""
    assert main(["--date", "2030-01-01"]) == 1

    assert "2024-01-01 to 2024-12-31" in capsys.readouterr().err
    assert not (published.parent / "predictions").exists()


def test_a_missing_mart_is_reported(published: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Rather than a traceback."""
    assert main([]) == 1

    assert "Flagging failed" in capsys.readouterr().err
    assert not (published.parent / "predictions").exists()
