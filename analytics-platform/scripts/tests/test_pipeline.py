"""Tests for running and publishing, with a substituted runner and a small warehouse."""

import json
from pathlib import Path

import duckdb
import pipeline
import pytest


def manifest(*names: str) -> str:
    """Build a dbt manifest with these marts, plus a model that is not one."""
    nodes = {
        name: {
            "resource_type": "model",
            "alias": name,
            "schema": "main_marts",
            "fqn": ["analytics", "marts", "alpha", name],
        }
        for name in names
    }
    nodes["staging"] = {
        "resource_type": "model",
        "alias": "staging",
        "schema": "main_staging",
        "fqn": ["analytics", "staging", "feed", "staging"],
    }
    return json.dumps({"nodes": nodes})


def fake_runner(paths: pipeline.Paths, marts: tuple[str, ...], failing: str = "", rows: int = 1):
    """Build a runner that stands in for ingestion and dbt, and records what ran."""
    ran: list[str] = []

    def run(step: pipeline.Step, cwd: Path) -> int:
        ran.append(step.name)
        if step.name == failing:
            return 1
        if step.name == "dbt build":
            paths.dbt_target.mkdir(parents=True, exist_ok=True)
            (paths.dbt_target / "manifest.json").write_text(manifest(*marts), encoding="utf-8")
            with duckdb.connect(str(paths.warehouse)) as connection:
                connection.execute("create schema if not exists main_marts")
                for name in marts:
                    connection.execute(
                        f"create or replace table main_marts.{name} as "
                        f"select range as id from range({rows})"
                    )
        return 0

    run.ran = ran
    return run


def count(path: Path) -> int:
    """Return the rows of a published file."""
    with duckdb.connect() as connection:
        return connection.execute("select count(*) from read_parquet(?)", [str(path)]).fetchone()[0]


@pytest.fixture
def paths(tmp_path: Path) -> pipeline.Paths:
    """A run over an empty temporary folder."""
    tmp_path.joinpath("data").mkdir()
    return pipeline.Paths(tmp_path, tmp_path / "data")


def test_publishes_only_the_marts(paths: pipeline.Paths) -> None:
    """Every mart gets one file and nothing else is left in the folder."""
    published = pipeline.run_pipeline(paths, fake_runner(paths, ("dim_a", "fct_b")))

    assert sorted(path.name for path in paths.published.iterdir()) == [
        "dim_a.parquet",
        "fct_b.parquet",
    ]
    assert [count(path) for path in published] == [1, 1]


def test_a_later_run_updates_files_and_drops_stale_ones(paths: pipeline.Paths) -> None:
    """A mart that no longer exists loses its file."""
    pipeline.run_pipeline(paths, fake_runner(paths, ("dim_a", "fct_b")))

    pipeline.run_pipeline(paths, fake_runner(paths, ("dim_a",), rows=3))

    assert [path.name for path in paths.published.iterdir()] == ["dim_a.parquet"]
    assert count(paths.published / "dim_a.parquet") == 3


@pytest.mark.parametrize(
    ("failing", "ran"),
    [("ingestion", ["ingestion"]), ("dbt build", ["ingestion", "dbt build"])],
)
def test_a_failed_step_stops_the_run_and_publishes_nothing_new(
    paths: pipeline.Paths, failing: str, ran: list[str]
) -> None:
    """A failed load, build or model test leaves the published files as they were."""
    pipeline.run_pipeline(paths, fake_runner(paths, ("dim_a",)))
    before = (paths.published / "dim_a.parquet").read_bytes()
    runner = fake_runner(paths, ("dim_a", "fct_b"), failing=failing, rows=5)

    with pytest.raises(pipeline.PipelineError, match=failing):
        pipeline.run_pipeline(paths, runner)

    assert runner.ran == ran
    assert [path.name for path in paths.published.iterdir()] == ["dim_a.parquet"]
    assert (paths.published / "dim_a.parquet").read_bytes() == before


def test_a_failed_export_changes_nothing(paths: pipeline.Paths) -> None:
    """One missing table keeps every old file, and no draft is left behind."""
    pipeline.run_pipeline(paths, fake_runner(paths, ("dim_a",)))
    marts = [pipeline.Mart("dim_a", "main_marts"), pipeline.Mart("gone", "main_marts")]
    before = (paths.published / "dim_a.parquet").read_bytes()

    with pytest.raises(duckdb.Error):
        pipeline.publish(marts, paths.warehouse, paths.published)

    assert [path.name for path in paths.published.iterdir()] == ["dim_a.parquet"]
    assert (paths.published / "dim_a.parquet").read_bytes() == before


def test_no_step_names_the_answer_key(paths: pipeline.Paths) -> None:
    """The pipeline is never pointed at the generator's answers."""
    for step in pipeline.build_steps(paths):
        assert "answer_key" not in " ".join((*step.command, *step.env.values()))
