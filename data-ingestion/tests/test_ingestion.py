"""Tests for planning and running loads, in a temporary folder with invented sources."""

from pathlib import Path

import duckdb
import pytest
from data_generation.tables import SOURCES, TABLES
from ingestion.__main__ import main
from ingestion.load import read_sources
from ingestion.plan import ConfigError, parse_source

CONFIG = "path: landing/shop\ntables:\n  - orders\n  - items\n"


def write_table(data_dir: Path, table: str, rows: int) -> None:
    """Write a landing file holding the numbers below ``rows``."""
    path = data_dir / "landing" / "shop" / f"{table}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as connection:
        connection.execute(f"copy (select range as id from range({rows})) to '{path.as_posix()}'")


def counts(warehouse: Path) -> dict[str, int]:
    """Return the rows of every loaded table."""
    with duckdb.connect(str(warehouse)) as connection:
        tables = connection.execute(
            "select table_schema || '.' || table_name from information_schema.tables order by 1"
        ).fetchall()
        return {
            name: connection.execute(f"select count(*) from {name}").fetchone()[0]
            for (name,) in tables
        }


@pytest.fixture
def setup(tmp_path: Path) -> list[str]:
    """One configured source with its files; returns the command line arguments."""
    (tmp_path / "sources" / "shop").mkdir(parents=True)
    (tmp_path / "sources" / "shop" / "source.yml").write_text(CONFIG, encoding="utf-8")
    write_table(tmp_path / "data", "orders", 3)
    write_table(tmp_path / "data", "items", 5)
    return ["--data-dir", str(tmp_path / "data"), "--sources-dir", str(tmp_path / "sources")]


def test_loads_every_table_and_replaces_it_on_a_rerun(tmp_path: Path, setup: list[str]) -> None:
    """A second run matches the current files, with nothing duplicated."""
    warehouse = tmp_path / "data" / "warehouse.duckdb"
    assert main(setup) == 0
    assert counts(warehouse) == {"raw_shop.items": 5, "raw_shop.orders": 3}

    write_table(tmp_path / "data", "orders", 4)

    assert main(setup) == 0
    assert counts(warehouse) == {"raw_shop.items": 5, "raw_shop.orders": 4}


def test_no_sources_loads_nothing(tmp_path: Path) -> None:
    """A repository without sources is not an error."""
    args = ["--data-dir", str(tmp_path), "--sources-dir", str(tmp_path / "none")]

    assert main(args) == 0
    assert counts(tmp_path / "warehouse.duckdb") == {}


@pytest.mark.parametrize("damage", [Path.unlink, lambda path: path.write_text("not parquet")])
def test_a_bad_file_fails_the_load_and_changes_nothing(
    tmp_path: Path, setup: list[str], capsys: pytest.CaptureFixture[str], damage
) -> None:
    """The message names the source, table and path, and earlier tables are untouched."""
    warehouse = tmp_path / "data" / "warehouse.duckdb"
    assert main(setup) == 0
    write_table(tmp_path / "data", "orders", 9)
    damage(tmp_path / "data" / "landing" / "shop" / "items.parquet")

    assert main(setup) == 1
    error = capsys.readouterr().err
    assert "shop.items" in error and "items.parquet" in error
    assert counts(warehouse)["raw_shop.orders"] == 3


@pytest.mark.parametrize(
    "text",
    [
        "path: [",
        "tables: [a]",
        "path: answer_key/shop\ntables: [a]",
        "path: landing/../answer_key\ntables: [a]",
        "path: landing\ntables: [a]",
        "path: landing/shop\ntables: []",
        "path: landing/shop\ntables: [a, a]",
        "path: landing/shop\ntables: ['a b']",
        "path: landing/shop\ntables: [a]\nextra: 1",
    ],
)
def test_bad_configuration_is_refused(text: str) -> None:
    """Only distinct, safely named tables under the landing folder can be configured."""
    with pytest.raises(ConfigError, match="shop/source.yml"):
        parse_source("shop", text)


def test_configured_generator_sources_name_every_table() -> None:
    """A table added to the generator must be added to its source too."""
    sources_dir = Path(__file__).parents[1] / "sources"

    for source in read_sources(sources_dir):
        if source.name in SOURCES:
            expected = [table.name for table in TABLES if table.source == source.name]
            assert sorted(source.tables) == sorted(expected)
