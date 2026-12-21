"""Write the tables as Parquet. The only module that writes data to disk."""

import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from data_generation.build import Data
from data_generation.tables import ANSWER_KEY, TABLES, Table

_TYPES = {
    "text": pa.string(),
    "integer": pa.int64(),
    "boolean": pa.bool_(),
    "date": pa.date32(),
    "timestamp": pa.timestamp("us"),
}
LANDING = "landing"


def schema(table: Table) -> pa.Schema:
    """Return the Parquet schema of a table."""
    return pa.schema([(column.name, _TYPES[column.kind]) for column in table.columns])


def table_path(data_dir: Path, table: Table) -> Path:
    """Return where a table is written under the data folder."""
    folder = data_dir / ANSWER_KEY
    if table.source != ANSWER_KEY:
        folder = data_dir / LANDING / table.source
    return folder / f"{table.name}.parquet"


def write(data: Data, data_dir: Path) -> None:
    """Replace the landing and answer key folders with these tables.

    Anything else under the data folder is left alone.

    Args:
        data: Rows by table name.
        data_dir: Folder to write under.
    """
    for folder in (data_dir / LANDING, data_dir / ANSWER_KEY):
        if folder.exists():
            shutil.rmtree(folder)
    for table in TABLES:
        path = table_path(data_dir, table)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(data[table.name], schema=schema(table)), path)
