"""Run the pipeline and serve its results.

Usage: ``uv run python analytics-platform/scripts/pipeline.py <run|serve|verify>``

``run`` loads the sources, builds and tests the models, then publishes the marts. ``serve``
starts Cube over the published files. ``verify`` checks all of it on a small temporary data set,
and is what the check command runs. It lives here because it spans several tasks.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import cube_server
import duckdb
from analytics_core import find_repo_root

PUBLISHED = "published"
# A reader may hold a file for a moment; Windows will not replace it until it lets go.
REPLACE_ATTEMPTS = 20
REPLACE_WAIT_SECONDS = 0.25


class PipelineError(RuntimeError):
    """Raised when a step fails; its message names the step."""


@dataclass(frozen=True)
class Paths:
    """Where one pipeline run reads and writes."""

    root: Path
    data: Path

    @property
    def warehouse(self) -> Path:
        """The DuckDB file that ingestion loads and dbt builds."""
        return self.data / "warehouse.duckdb"

    @property
    def published(self) -> Path:
        """The folder of mart files that consumers read."""
        return self.data / PUBLISHED

    @property
    def dbt_project(self) -> Path:
        """The dbt project."""
        return self.root / "data-modeling"

    @property
    def dbt_target(self) -> Path:
        """Where dbt writes its build output for this data folder."""
        return self.data / "dbt"


@dataclass(frozen=True)
class Step:
    """One command of the pipeline."""

    name: str
    command: tuple[str, ...]
    env: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Mart:
    """One table to publish."""

    name: str
    schema: str


Runner = Callable[[Step, Path], int]


def build_steps(paths: Paths) -> tuple[Step, ...]:
    """List the commands that must all succeed before anything is published."""
    project = str(paths.dbt_project)
    ingest = (sys.executable, "-m", "ingestion", "--data-dir", str(paths.data))
    # Not the ``dbt`` launcher, which Windows Application Control can block.
    dbt = (
        sys.executable,
        "-c",
        "from dbt.cli.main import cli; cli()",
        "build",
        "--project-dir",
        project,
        "--profiles-dir",
        project,
        "--target-path",
        str(paths.dbt_target),
        "--log-path",
        str(paths.dbt_target / "logs"),
    )
    return (
        Step("ingestion", ingest),
        Step("dbt build", dbt, {"ANALYTICS_WAREHOUSE": str(paths.warehouse)}),
    )


def marts_in(manifest: Mapping) -> list[Mart]:
    """List the mart tables a dbt manifest describes, ordered by name."""
    return sorted(
        (
            Mart(node["alias"], node["schema"])
            for node in manifest["nodes"].values()
            if node["resource_type"] == "model" and node["fqn"][1] == "marts"
        ),
        key=lambda mart: mart.name,
    )


def run_step(step: Step, cwd: Path) -> int:
    """Run one step's command, streaming its output, and return its exit code."""
    environment = {**os.environ, **step.env}
    return subprocess.run(step.command, cwd=cwd, env=environment, check=False).returncode


def replace(source: Path, target: Path) -> None:
    """Move a file over another, waiting briefly while a reader holds the old one.

    Raises:
        PipelineError: If the old file stays locked.
    """
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            source.replace(target)
            return
        except PermissionError as error:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise PipelineError(f"publish: cannot replace {target}: {error}") from error
            time.sleep(REPLACE_WAIT_SECONDS)


def publish(marts: Sequence[Mart], warehouse: Path, folder: Path) -> list[Path]:
    """Copy each mart to its own Parquet file and drop files of marts that are gone.

    Every file is written beside its target first, so a failed export changes nothing.

    Args:
        marts: Tables to publish.
        warehouse: DuckDB file that holds them.
        folder: Destination, which holds only published marts.

    Returns:
        The published files.
    """
    folder.mkdir(parents=True, exist_ok=True)
    pending: list[tuple[Path, Path]] = []
    try:
        with duckdb.connect(str(warehouse), read_only=True) as connection:
            for mart in marts:
                target = folder / f"{mart.name}.parquet"
                draft = folder / f"{mart.name}.parquet.tmp"
                pending.append((draft, target))
                # Ordered, so that the same data always gives the same file content.
                connection.execute(
                    f'copy (select * from "{mart.schema}"."{mart.name}" order by all) '
                    "to ? (format parquet)",
                    [str(draft)],
                )
        for draft, target in pending:
            replace(draft, target)
    finally:
        for draft, _ in pending:
            draft.unlink(missing_ok=True)
    published = [target for _, target in pending]
    for stale in set(folder.glob("*.parquet")) - set(published):
        stale.unlink()
    return published


def run_pipeline(paths: Paths, runner: Runner = run_step) -> list[Path]:
    """Load, build, test and publish, stopping at the first failure.

    Args:
        paths: Where to read and write.
        runner: Executes one step and returns its exit code.

    Returns:
        The published files.

    Raises:
        PipelineError: If a step fails. Published files are then as they were.
    """
    for step in build_steps(paths):
        print(f"== {step.name}", flush=True)
        if runner(step, paths.root) != 0:
            raise PipelineError(f"{step.name} failed; nothing was published")
    print("== publish", flush=True)
    manifest = json.loads((paths.dbt_target / "manifest.json").read_text(encoding="utf-8"))
    try:
        return publish(marts_in(manifest), paths.warehouse, paths.published)
    except duckdb.Error as error:
        raise PipelineError(f"publish failed: {error}") from error


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(description="Run the analytics pipeline.")
    parser.add_argument("--data-dir", type=Path, help="default: data/ in the repository")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="load, build, test and publish")
    serve = commands.add_parser("serve", help="start Cube on this machine, until interrupted")
    serve.add_argument("--port", type=int, default=cube_server.DEFAULT_PORT)
    commands.add_parser("verify", help="check the whole pipeline on temporary data")
    return parser


def serve_cube(paths: Paths, port: int) -> int:
    """Run Cube in the foreground over the published files.

    Raises:
        CubeError: If Cube cannot start.
    """
    folder = paths.root / "semantic-modeling"
    command = cube_server.server_command(folder)
    if cube_server.is_listening(port):
        raise cube_server.CubeError(f"port {port} is already in use")
    print(f"Serving on http://127.0.0.1:{port}/cubejs-api/v1/ (Ctrl+C stops it)", flush=True)
    try:
        return subprocess.run(
            command,
            cwd=folder,
            env=cube_server.environment(paths.published, port),
            check=False,
        ).returncode
    except KeyboardInterrupt:
        return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and run it."""
    args = build_parser().parse_args(argv)
    root = find_repo_root(Path(__file__))
    paths = Paths(root, (args.data_dir or root / "data").resolve())
    try:
        if args.command == "serve":
            return serve_cube(paths, args.port)
        if args.command == "verify":
            # Imported here because it builds on this module.
            import verify

            verify.verify(root)
            print("Pipeline verified.")
            return 0
        published = run_pipeline(paths)
    except (PipelineError, cube_server.CubeError) as error:
        print(f"Pipeline failed: {error}", file=sys.stderr)
        return 1
    print(f"Published {len(published)} mart(s) to {paths.published}")
    return 0


if __name__ == "__main__":
    # Import under its own name, so that this module and ``verify`` share one set of classes.
    import pipeline

    sys.exit(pipeline.main())
