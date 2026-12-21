"""Tests for verification: substituted steps, and a real Cube over an invented model."""

from pathlib import Path

import cube_server
import duckdb
import pipeline
import pytest
import verify
from analytics_core import find_repo_root

SEMANTIC = find_repo_root(Path(__file__)) / "semantic-modeling"
CUBE = """\
cubes:
  - name: things
    description: Invented things.
    meta:
      primary_domain: alpha
    sql: SELECT * FROM read_parquet('things.parquet')
    dimensions:
      - name: colour
        description: Colour.
        sql: {column}
        type: string
    measures:
      - name: count
        description: Number of things.
        type: count
"""


def described(**changes: object) -> dict:
    """Build a complete metadata entry, with any changes."""
    member = {"name": "things.count", "description": "Things."}
    cube = {
        "name": "things",
        "description": "Things.",
        "meta": {"primary_domain": "alpha"},
        "measures": [member],
        "dimensions": [],
    }
    return cube | changes


def test_complete_metadata_has_no_problems() -> None:
    """Descriptions and an owner are all that is asked."""
    assert verify.metadata_problems([described()]) == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"description": ""}, "things: has no description"),
        ({"meta": None}, "things: names no primary_domain"),
        ({"measures": [{"name": "things.total"}]}, "things.total: has no description"),
        ({"dimensions": [{"name": "things.size"}]}, "things.size: has no description"),
    ],
)
def test_missing_descriptions_and_owners_are_named(changes: dict, expected: str) -> None:
    """Each gap names what has it."""
    assert verify.metadata_problems([described(**changes)]) == [expected]


@pytest.mark.parametrize(
    ("which", "version", "expected"),
    [
        (None, "v24.0.0", "Node.js was not found"),
        ("node", "v18.2.0", "too old"),
        ("node", "v24.0.0", "npm ci"),
    ],
)
def test_missing_node_or_packages_say_how_to_install(
    tmp_path: Path, which: str | None, version: str, expected: str
) -> None:
    """Each message names the command that fixes it."""
    with pytest.raises(cube_server.CubeError, match=expected) as caught:
        cube_server.server_command(tmp_path, lambda _: which, lambda _: version)

    assert "npm ci" in str(caught.value)


def test_a_failing_step_stops_verification_before_cube_starts(tmp_path: Path) -> None:
    """The temporary folder is removed and the message names the step."""
    used: list[str] = []

    def runner(step: pipeline.Step, cwd: Path) -> int:
        used.append(step.command[step.command.index("--data-dir") + 1])
        return 1

    with pytest.raises(pipeline.PipelineError, match="generate"):
        verify.verify(tmp_path, runner, server_command=lambda folder: None)

    assert not Path(used[0]).exists()


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Serve a one-cube model with a real Cube; returns a way to choose its column."""
    try:
        cube_server.server_command(SEMANTIC)
    except cube_server.CubeError as error:
        # The pipeline gate fails with the same message, so this is not silently lost.
        pytest.skip(str(error))
    with duckdb.connect() as connection:
        target = (tmp_path / "things.parquet").as_posix()
        connection.execute(f"copy (select 'red' as colour) to '{target}'")
    monkeypatch.setenv("ANALYTICS_MODEL", str(tmp_path / "model"))

    def serve(column: str, port: int):
        (tmp_path / "model").mkdir(exist_ok=True)
        model = tmp_path / "model" / "things.yml"
        model.write_text(CUBE.format(column=column), encoding="utf-8")
        # Neither is a model, and Cube would reject both if it read them.
        (tmp_path / "model" / "ownership.yml").write_text("secondary_domains: []\n")
        (tmp_path / "model" / "tests").mkdir(exist_ok=True)
        (tmp_path / "model" / "tests" / "test_x.py").write_text("raise SystemExit\n")
        return cube_server.running(SEMANTIC, tmp_path, port, tmp_path / "cube.log")

    return serve


def test_a_good_model_passes_and_nothing_is_left_listening(served) -> None:
    """The server stops with the block."""
    port = cube_server.free_port()

    with served("colour", port) as url:
        assert verify.check_served(url) == 1

    assert not cube_server.is_listening(port)


def test_a_missing_column_names_the_cube_and_stops_the_server(served) -> None:
    """A count alone would not notice, so every member is queried."""
    port = cube_server.free_port()

    with (
        pytest.raises(cube_server.CubeError, match="things cannot be queried"),
        served("no_such_column", port) as url,
    ):
        verify.check_served(url)

    assert not cube_server.is_listening(port)


def test_a_taken_port_is_refused(served) -> None:
    """Another server must not be mistaken for the one just started."""
    port = cube_server.free_port()

    refused = pytest.raises(cube_server.CubeError, match="already in use")

    with served("colour", port), refused, served("colour", port):
        pass
