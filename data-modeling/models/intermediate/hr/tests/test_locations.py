"""A location spelling nobody has listed must stop the build and be named."""

import shutil
from pathlib import Path

import duckdb
import pytest


def test_unknown_spelling_is_named(build_dir: Path, tmp_path: Path) -> None:
    """Querying the model raises, with the spelling in the message."""
    copy = tmp_path / "warehouse.duckdb"
    shutil.copy(build_dir / "warehouse.duckdb", copy)

    with duckdb.connect(str(copy)) as connection:
        connection.execute("update raw_hris.job_assignment set work_location = 'Narnia'")
        with pytest.raises(duckdb.Error, match="unknown location spelling: Narnia"):
            connection.execute(
                "select count(location_code) from main_intermediate.int_assignment_history"
            ).fetchall()
