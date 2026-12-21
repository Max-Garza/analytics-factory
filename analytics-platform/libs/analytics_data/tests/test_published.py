"""Tests for reading published marts."""

from pathlib import Path

import duckdb
import pytest
from analytics_data.published import MissingDataError, connect, published_dir, read_published


def test_published_folder_can_be_redirected(tmp_path: Path) -> None:
    """Without the variable it is the repository's own."""
    assert published_dir({"ANALYTICS_PUBLISHED": str(tmp_path)}) == tmp_path
    assert published_dir({}).parts[-2:] == ("data", "published")


def test_mart_is_read_and_released(tmp_path: Path) -> None:
    """The file can be replaced straight after reading, by name or through SQL."""
    path = tmp_path / "things.parquet"
    duckdb.sql("select 1 as id").write_parquet(str(path))

    assert read_published("things", tmp_path).to_dict("records") == [{"id": 1}]
    with connect(tmp_path) as connection:
        assert connection.execute("select id from things").fetchall() == [(1,)]
    path.unlink()


@pytest.mark.parametrize("read", [lambda folder: read_published("things", folder), connect])
def test_nothing_published_says_what_to_do(tmp_path: Path, read) -> None:
    """A fresh repository has published nothing."""
    with pytest.raises(MissingDataError, match="run the pipeline"):
        read(tmp_path)
