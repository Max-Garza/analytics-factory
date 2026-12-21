"""Check that the owner each model, seed, cube and view states matches where its file sits.

Pure functions only. dbt and Cube read the owner from metadata; code owners come from the path
and ownership files. This keeps the two from drifting apart.
"""

from collections.abc import Iterator
from pathlib import PurePosixPath

from registry import OWNERSHIP_FILE, Registry, Snapshot, parse_ownership, primary_domain
from ruamel.yaml import YAML

DBT_MODELS = "data-modeling/models/"
DBT_SEEDS = "data-modeling/seeds/"
CUBE_MODELS = "semantic-modeling/model/"


def check_model_owners(files: Snapshot, registry: Registry) -> list[str]:
    """Report entries whose stated owner is missing or wrong, and models with no entry.

    Args:
        files: Repository snapshot.
        registry: Parsed registries.

    Returns:
        One message per problem.
    """
    declared, _ = parse_ownership(files, registry)
    problems: list[str] = []
    described: set[str] = set()
    for path, name, meta in _entries(files):
        described.add(name)
        expected = _owner(path, registry, declared)
        stated = meta.get("primary_domain")
        if stated != expected:
            problems.append(
                f"{path}: {name} states primary_domain '{stated}', but its folder "
                f"belongs to '{expected}'"
            )
    for path in sorted(files):
        model = PurePosixPath(path)
        built = (path.startswith(DBT_MODELS) and model.suffix == ".sql") or (
            path.startswith(DBT_SEEDS) and model.suffix == ".csv"
        )
        if built and model.stem not in described:
            problems.append(f"{path}: has no properties entry stating its owner")
    return problems


def _entries(files: Snapshot) -> Iterator[tuple[str, str, dict]]:
    """Yield the file, name and metadata of every model, seed, cube and view."""
    for path, text in sorted(files.items()):
        if not path.endswith(".yml"):
            continue
        dbt = path.startswith((DBT_MODELS, DBT_SEEDS))
        if not dbt and not path.startswith(CUBE_MODELS):
            continue
        data = YAML(typ="safe", pure=True).load(text)
        for key in ("models", "seeds") if dbt else ("cubes", "views"):
            for entry in (data or {}).get(key, []):
                holder = entry.get("config", {}) if dbt else entry
                yield path, entry["name"], holder.get("meta", {})


def _owner(path: str, registry: Registry, declared: dict) -> str | None:
    if domain := primary_domain(path, registry):
        return domain
    for folder in PurePosixPath(path).parents:
        if ownership := declared.get(f"{folder}/{OWNERSHIP_FILE}"):
            return ownership.primary
    return None
