"""Fixtures for checks that need a built pipeline.

Those checks live beside the models and cubes they cover, and run when ``ANALYTICS_BUILD``
names the data folder of a finished run, and ``ANALYTICS_CUBE_URL`` a Cube serving it. Without
them they are skipped.
"""

import os
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

import cube_server
import duckdb
import pytest


@pytest.fixture(scope="session")
def build_dir() -> Path:
    """The data folder of a finished pipeline run."""
    value = os.environ.get("ANALYTICS_BUILD")
    if not value:
        pytest.skip("needs a built pipeline: set ANALYTICS_BUILD to its data folder")
    return Path(value).resolve()


@pytest.fixture
def warehouse(build_dir: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """A read-only connection to the built warehouse."""
    with duckdb.connect(str(build_dir / "warehouse.duckdb"), read_only=True) as connection:
        yield connection


@pytest.fixture(scope="session")
def cube_query() -> Callable[[dict], list[dict]]:
    """Run a query against the Cube that serves the build."""
    url = os.environ.get("ANALYTICS_CUBE_URL")
    if not url:
        pytest.skip("needs Cube serving a build: set ANALYTICS_CUBE_URL")
    return partial(cube_server.load, url)
