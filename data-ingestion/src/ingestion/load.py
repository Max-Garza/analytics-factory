"""Read source configurations from disk and load their files: the ingestion shell."""

from collections.abc import Sequence
from pathlib import Path

import duckdb

from ingestion.plan import CONFIG_FILE, Load, Source, parse_source


class LoadError(RuntimeError):
    """Raised when a configured file cannot be loaded."""


def read_sources(sources_dir: Path) -> list[Source]:
    """Read every configured source. A missing folder means there are none.

    Args:
        sources_dir: Folder holding one folder per source.

    Returns:
        The sources, ordered by name.

    Raises:
        ConfigError: If a configuration cannot be used.
    """
    return [
        parse_source(path.parent.name, path.read_text(encoding="utf-8"))
        for path in sorted(sources_dir.glob(f"*/{CONFIG_FILE}"))
    ]


def run_loads(loads: Sequence[Load], connection: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Replace each warehouse table with the content of its file, all or nothing.

    Args:
        loads: Files to load.
        connection: Open warehouse connection.

    Returns:
        Rows loaded by ``schema.table``.

    Raises:
        LoadError: If a file is missing or unreadable. The warehouse is left as it was.
    """
    for item in loads:
        if not item.file.is_file():
            raise LoadError(f"{item.source}.{item.table}: missing file {item.file}")
    counts = {}
    connection.begin()
    try:
        for item in loads:
            name = f'"{item.schema}"."{item.table}"'
            connection.execute(f'create schema if not exists "{item.schema}"')
            try:
                connection.execute(
                    f"create or replace table {name} as select * from read_parquet(?)",
                    [str(item.file)],
                )
            except duckdb.Error as error:
                raise LoadError(
                    f"{item.source}.{item.table}: cannot read {item.file}: {error}"
                ) from error
            counts[f"{item.schema}.{item.table}"] = connection.execute(
                f"select count(*) from {name}"
            ).fetchone()[0]
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return counts
