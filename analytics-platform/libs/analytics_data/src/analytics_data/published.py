"""Read the published marts without holding any file or database open."""

import os
from collections.abc import Mapping
from pathlib import Path

import duckdb
import pandas as pd
from analytics_core import find_repo_root

PUBLISHED_VARIABLE = "ANALYTICS_PUBLISHED"


class MissingDataError(FileNotFoundError):
    """Raised when a published mart does not exist, usually before the first pipeline run."""


def published_dir(environment: Mapping[str, str] = os.environ) -> Path:
    """Return the folder of published marts.

    Args:
        environment: May name another folder in ``ANALYTICS_PUBLISHED``, as Cube's does.

    Returns:
        That folder, or ``data/published`` in the repository.
    """
    if folder := environment.get(PUBLISHED_VARIABLE):
        return Path(folder)
    return find_repo_root(Path(__file__)) / "data" / "published"


def connect(folder: Path) -> duckdb.DuckDBPyConnection:
    """Open an in-memory database with one view per published mart, for SQL over them.

    Never the warehouse, which would block the pipeline.

    Args:
        folder: Folder of published marts.

    Returns:
        A connection to close when done.

    Raises:
        MissingDataError: If nothing has been published.
    """
    files = sorted(folder.glob("*.parquet"))
    if not files:
        raise MissingDataError(f"nothing is published in {folder}; run the pipeline first")
    connection = duckdb.connect()
    for file in files:
        connection.read_parquet(str(file)).create_view(file.stem)
    return connection


def read_published(table: str, folder: Path) -> pd.DataFrame:
    """Read one mart into memory.

    Args:
        table: Mart name, such as ``dim_date``.
        folder: Folder of published marts.

    Returns:
        Every row of the mart.

    Raises:
        MissingDataError: If the mart has not been published.
    """
    path = folder / f"{table}.parquet"
    if not path.is_file():
        raise MissingDataError(f"{path} does not exist; run the pipeline first")
    with duckdb.connect() as connection:
        return connection.execute("select * from read_parquet(?)", [str(path)]).df()
