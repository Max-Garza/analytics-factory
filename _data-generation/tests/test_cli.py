"""Writing Parquet through the command line, in a temporary folder."""

from pathlib import Path

import pyarrow.parquet as pq
import pytest
from data_generation import __main__ as cli
from data_generation.build import Data
from data_generation.tables import SOURCES, TABLES
from data_generation.writer import schema, table_path


def _generate(data_dir: Path, scale: float, *extra: str) -> int:
    return cli.main(["generate", "--scale", str(scale), "--data-dir", str(data_dir), *extra])


def test_writes_every_table_with_its_schema(
    tmp_path: Path, small: Data, small_scale: float
) -> None:
    """Each source has its folder, and the files hold the built rows."""
    assert _generate(tmp_path, small_scale) == 0
    assert sorted(path.name for path in (tmp_path / "landing").iterdir()) == sorted(SOURCES)
    for table in TABLES:
        written = pq.read_table(table_path(tmp_path, table))
        assert written.schema.equals(schema(table)), table.name
        assert written.to_pylist() == small[table.name], table.name


def test_a_new_run_replaces_the_old_output(tmp_path: Path, small_scale: float) -> None:
    """Leftover files go, but other things in the data folder stay."""
    stale = tmp_path / "landing" / "old" / "gone.parquet"
    kept = tmp_path / "warehouse.duckdb"
    stale.parent.mkdir(parents=True)
    stale.write_text("old")
    kept.write_text("mine")
    assert _generate(tmp_path, small_scale) == 0
    assert not stale.exists()
    assert kept.read_text() == "mine"


@pytest.mark.parametrize("extra", [("--scale", "0"), ("--seed", "abc")])
def test_invalid_arguments_change_nothing(
    tmp_path: Path, small_scale: float, extra: tuple[str, str]
) -> None:
    """A bad value stops the command before anything is written."""
    with pytest.raises(SystemExit) as stopped:
        _generate(tmp_path, small_scale, *extra)
    assert stopped.value.code == 2
    assert not (tmp_path / "landing").exists()
