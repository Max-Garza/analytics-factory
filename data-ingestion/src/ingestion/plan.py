"""Decide what to load from the source configurations. Pure functions only."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

CONFIG_FILE = "source.yml"
# The only part of the data folder a source may read, which keeps the answer key out.
LANDING = "landing"

_NAME = re.compile(r"[a-z][a-z0-9_]*")
_FIELDS = {"path", "tables"}


class ConfigError(ValueError):
    """Raised when a source configuration cannot be used."""


@dataclass(frozen=True)
class Source:
    """One source system: the folder its files are in and the tables to load."""

    name: str
    path: str
    tables: tuple[str, ...]

    @property
    def schema(self) -> str:
        """The warehouse schema its tables are loaded into."""
        return f"raw_{self.name.replace('-', '_')}"


@dataclass(frozen=True)
class Load:
    """One file to load into one warehouse table."""

    source: str
    schema: str
    table: str
    file: Path


def parse_source(name: str, text: str) -> Source:
    """Read one source configuration.

    Args:
        name: Source name, taken from its folder.
        text: Content of the configuration file.

    Returns:
        The source.

    Raises:
        ConfigError: If the content is not a usable configuration.
    """
    where = f"{name}/{CONFIG_FILE}"
    try:
        data = YAML(typ="safe", pure=True).load(text)
    except YAMLError as error:
        raise ConfigError(f"{where}: invalid YAML: {' '.join(str(error).split())}") from error
    if not isinstance(data, dict) or set(data) != _FIELDS:
        raise ConfigError(f"{where}: must have exactly the fields 'path' and 'tables'")

    path, tables = data["path"], data["tables"]
    parts = PurePosixPath(path).parts if isinstance(path, str) else ()
    if len(parts) < 2 or parts[0] != LANDING or ".." in parts:
        raise ConfigError(f"{where}: 'path' must be a folder under '{LANDING}/'")
    valid = isinstance(tables, list) and tables and len(set(map(str, tables))) == len(tables)
    if not valid or not all(isinstance(item, str) and _NAME.fullmatch(item) for item in tables):
        raise ConfigError(f"{where}: 'tables' must be a list of distinct table names")
    return Source(name, path, tuple(tables))


def load_plan(sources: Iterable[Source], data_dir: Path) -> list[Load]:
    """List every file to load.

    Args:
        sources: Parsed sources.
        data_dir: Folder that holds the landing files.

    Returns:
        One load per table, in source and table order.
    """
    return [
        Load(source.name, source.schema, table, data_dir / source.path / f"{table}.parquet")
        for source in sources
        for table in source.tables
    ]
