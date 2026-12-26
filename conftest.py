"""Fixtures for every test, and for checks that need a built pipeline.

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


@pytest.fixture(autouse=True)
def no_git_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep git run by a test in that test's own repository.

    A commit hook runs the tests with variables such as ``GIT_INDEX_FILE`` naming the commit's
    index. Inherited by a test's ``git add`` in a temporary repository, they would write its files
    into the commit being made.
    """
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)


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
