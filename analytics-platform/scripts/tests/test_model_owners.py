"""Tests that stated model owners agree with their folders, here and in the repository."""

from pathlib import Path

import repository
from analytics_core import find_repo_root
from model_owners import check_model_owners
from registry import Domain, Registry, Task, parse_registry

REGISTRY = Registry(
    domains={slug: Domain(slug, slug, slug, ("lead",), ("@x",)) for slug in ("alpha", "beta")},
    tasks={
        "data-modeling": Task(
            "data-modeling", ("models/marts", "seeds"), ("models/staging",), track="persistent"
        ),
        "semantic-modeling": Task("semantic-modeling", ("model/cubes",), track="persistent"),
    },
)
MART = "data-modeling/models/marts/alpha"
STAGING = "data-modeling/models/staging/feed"
CUBES = "semantic-modeling/model/cubes/alpha"


def dbt(name: str, owner: str) -> str:
    """Build a dbt properties file with one model."""
    return f"models:\n  - name: {name}\n    config:\n      meta:\n        primary_domain: {owner}\n"


def cube(name: str, owner: str) -> str:
    """Build a Cube file with one cube."""
    return f"cubes:\n  - name: {name}\n    meta:\n      primary_domain: {owner}\n"


def snapshot(mart: str, staging: str, cubes: str) -> dict[str, str]:
    """Build a repository whose models state the given owners."""
    return {
        f"{MART}/fct.sql": "select 1",
        f"{MART}/_models.yml": dbt("fct", mart),
        f"{STAGING}/ownership.yml": "primary_domain: beta\n",
        f"{STAGING}/stg.sql": "select 1",
        f"{STAGING}/_models.yml": dbt("stg", staging),
        f"{CUBES}/c.yml": cube("c", cubes),
    }


def test_matching_owners_pass() -> None:
    """Domain folders and source folders both give the expected owner."""
    assert check_model_owners(snapshot("alpha", "beta", "alpha"), REGISTRY) == []


def test_each_mismatch_and_missing_entry_is_reported() -> None:
    """A wrong owner in any layer is named, as is a model nobody described."""
    files = snapshot("beta", "alpha", "beta")
    files[f"{MART}/extra.sql"] = "select 1"

    problems = check_model_owners(files, REGISTRY)

    assert len(problems) == 4
    assert any("fct states primary_domain 'beta'" in problem for problem in problems)
    assert any("extra.sql: has no properties entry" in problem for problem in problems)


def test_the_repository_owners_agree() -> None:
    """Every real model, cube and view states the owner of its folder."""
    files = repository.read_snapshot(find_repo_root(Path(__file__)))
    registry, _ = parse_registry(files)

    assert check_model_owners(files, registry) == []


def test_seeds_state_their_owner_too() -> None:
    """A wrong owner and a file nobody described are both named."""
    seeds = "data-modeling/seeds/alpha"
    entry = dbt("listed", "beta").replace("models:", "seeds:")
    files = {f"{seeds}/listed.csv": "a\n", f"{seeds}/unlisted.csv": "a\n"}
    files[f"{seeds}/_seeds.yml"] = entry

    problems = check_model_owners(files, REGISTRY)

    assert len(problems) == 2
    assert any("listed states primary_domain 'beta'" in problem for problem in problems)
    assert any("unlisted.csv: has no properties entry" in problem for problem in problems)
