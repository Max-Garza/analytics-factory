"""Check the whole pipeline on a small data set in a temporary folder.

Nothing here names a domain, so it still passes, with less to do, after the demo is cleared.
"""

import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import cube_server
import pipeline

SCALE = "0.1"
# Checks that need a build live in these folders, inside the domain folders they cover.
CHECK_FOLDERS = (
    "data-modeling/models/*/*/tests",
    "semantic-modeling/model/*/*/tests",
    "business-intelligence/dashboards/*/*/tests",
    "business-intelligence/write-tools/*/*/tests",
    "data-analysis/*/*/tests",
    "data-pulls/*/*/tests",
    "predictive-modeling/rule-engines/*/*/tests",
    "reverse-etl/spreadsheets/*/*/tests",
)


def metadata_problems(cubes: Sequence[Mapping]) -> list[str]:
    """Report anything a consumer can see that lacks a description or an owner.

    Args:
        cubes: Cubes and views as Cube's metadata lists them.

    Returns:
        One message per problem.
    """
    problems = []
    for cube in cubes:
        if not cube.get("description"):
            problems.append(f"{cube['name']}: has no description")
        if not (cube.get("meta") or {}).get("primary_domain"):
            problems.append(f"{cube['name']}: names no primary_domain")
        problems.extend(
            f"{member['name']}: has no description"
            for member in (*cube["measures"], *cube["dimensions"])
            if not member.get("description")
        )
    return problems


def probe_query(cube: Mapping) -> dict:
    """Ask for every member at once, so that a wrong column or join cannot go unnoticed."""
    return {
        "measures": [member["name"] for member in cube["measures"]],
        "dimensions": [member["name"] for member in cube["dimensions"]],
        "limit": 1,
    }


def check_served(url: str) -> int:
    """Check the metadata and query every cube and view.

    Args:
        url: Base URL of a running Cube.

    Returns:
        The number of cubes and views.

    Raises:
        CubeError: If anything is undescribed or cannot be queried, naming it.
    """
    cubes = cube_server.meta(url)
    if problems := metadata_problems(cubes):
        raise cube_server.CubeError("\n".join(problems))
    for cube in cubes:
        try:
            cube_server.load(url, probe_query(cube))
        except cube_server.CubeError as error:
            raise cube_server.CubeError(f"{cube['name']} cannot be queried: {error}") from error
    return len(cubes)


def verify(
    root: Path,
    runner: pipeline.Runner = pipeline.run_step,
    server_command: Callable[[Path], object] = cube_server.server_command,
) -> None:
    """Generate, run, serve and check, leaving the contributor's data alone.

    Args:
        root: Repository root.
        runner: Executes one step and returns its exit code.
        server_command: Checks that Cube can run; fails fast if it cannot.

    Raises:
        CubeError: If Cube cannot run or a cube or view is wrong.
        PipelineError: If a step fails.
    """
    semantic = root / "semantic-modeling"
    server_command(semantic)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        paths = pipeline.Paths(root, Path(folder).resolve())
        generate = (
            sys.executable,
            *("-m", "data_generation", "generate", "--scale", SCALE),
            *("--data-dir", str(paths.data)),
        )
        _run(pipeline.Step("generate", generate), root, runner)
        pipeline.run_pipeline(paths, runner)
        with cube_server.running(
            semantic, paths.published, cube_server.free_port(), paths.data / "cube.log"
        ) as url:
            print("== semantic layer", flush=True)
            print(f"{check_served(url)} cube(s) and view(s) answered", flush=True)
            # Rebuilding must work while Cube is serving.
            pipeline.run_pipeline(paths, runner)
            check_served(url)
            _run_checks(paths, url, runner)


def _run_checks(paths: pipeline.Paths, url: str, runner: pipeline.Runner) -> None:
    folders = sorted(
        str(folder) for pattern in CHECK_FOLDERS for folder in paths.root.glob(pattern)
    )
    if not folders:
        return
    command = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *folders)
    env = {"ANALYTICS_BUILD": str(paths.data), "ANALYTICS_CUBE_URL": url}
    _run(pipeline.Step("checks", command, env), paths.root, runner)


def _run(step: pipeline.Step, root: Path, runner: pipeline.Runner) -> None:
    print(f"== {step.name}", flush=True)
    if runner(step, root) != 0:
        raise pipeline.PipelineError(f"{step.name} failed")
