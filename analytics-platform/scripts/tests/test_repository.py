"""Checks on this repository itself, so that the check command and CI enforce ownership."""

import os
import re
import subprocess
import sys
from pathlib import Path

import check
import documents
import manage
import operations
import pytest
import repository
from analytics_core import find_repo_root

ROOT = find_repo_root(Path(__file__))
NEEDED = "scaling-needed"
DEPENDENT = "scaling-dependent"


def test_domains_tasks_and_code_owners_are_consistent() -> None:
    """Failures list every problem; ``manage.py validate`` gives the same list."""
    assert operations.validate(repository.read_snapshot(ROOT)) == []


def test_a_plan_can_remove_a_single_file(tmp_path: Path) -> None:
    """The preview lists it, applying removes it and its neighbors stay."""
    (tmp_path / "kept").mkdir()
    (tmp_path / "kept" / "record.yml").write_text("a", encoding="utf-8")
    (tmp_path / "kept" / "other.md").write_text("b", encoding="utf-8")
    removes = ("kept/record.yml",)

    found = repository.files_to_remove(tmp_path, removes, git=lambda args, root: "")
    repository.apply_plan(operations.Plan(removes=removes), tmp_path)

    assert found == {"kept/record.yml": False}
    assert [path.name for path in (tmp_path / "kept").iterdir()] == ["other.md"]


def _copy_repository(target: Path) -> None:
    """Copy every file git knows about into an empty folder and make it a repository."""
    for name in repository.read_snapshot(ROOT):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_bytes((ROOT / name).read_bytes())
    subprocess.run(["git", "init"], cwd=target, check=True, capture_output=True)


def _contents(root: Path) -> dict[str, bytes]:
    return {name: (root / name).read_bytes() for name in repository.read_snapshot(root)}


def test_a_dependent_domain_protects_another_and_can_be_removed_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Scale a copy of the repository by two domains, one depending on the other, then undo it."""
    if not operations.parse_registry(repository.read_snapshot(ROOT))[0].locations():
        pytest.skip("no task is organized by domain")
    _copy_repository(tmp_path)

    def run(*args: str) -> int:
        return manage.main(["--root", str(tmp_path), *args])

    before = _contents(tmp_path)
    for slug in (NEEDED, DEPENDENT):
        assert (
            run(
                *("domain", "onboard", slug),
                *("--name", slug, "--description", "Temporary."),
                *("--business-owner", "Nobody", "No Body", "nobody@example.com"),
                *("--code-owner", "@nobody"),
            )
            == 0
        )
    registry, _ = operations.parse_registry(repository.read_snapshot(tmp_path))
    work = f"{registry.locations()[0]}/{DEPENDENT}/uses-another"
    (tmp_path / work).mkdir(parents=True)
    (tmp_path / work / "ownership.yml").write_text(
        f"secondary_domains:\n  - {NEEDED}\n", encoding="utf-8"
    )
    assert run("codeowners") == 0
    assert run("validate") == 0

    with_dependency = _contents(tmp_path)
    assert run("domain", "delete", NEEDED, "--yes") == 1
    assert f"{work}/ownership.yml: declares '{NEEDED}'" in capsys.readouterr().err
    assert _contents(tmp_path) == with_dependency

    assert run("domain", "delete", DEPENDENT, "--yes") == 0
    assert run("domain", "delete", NEEDED, "--yes") == 0
    assert _contents(tmp_path) == before


def _generator(root: Path) -> dict[str, bytes]:
    """Return the files of the data generator."""
    files = _contents(root)
    return {name: files[name] for name in files if name.startswith("_data-generation/")}


def _fingerprint(root: Path) -> str:
    """Return the digest of a small data set made by the generator in this copy."""
    code = "from data_generation.build import build, digest; print(digest(build(scale=0.05)))"
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(root / "_data-generation" / "src")},
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_the_demo_can_be_cleared_and_the_data_generated_again(tmp_path: Path) -> None:
    """Clear a copy of the repository, then run its untouched generator."""
    demo = operations.DEMO_DOMAIN
    if demo not in operations.parse_registry(repository.read_snapshot(ROOT))[0].domains:
        pytest.skip("the demo has been cleared")
    _copy_repository(tmp_path)

    before, data = _generator(tmp_path), _fingerprint(tmp_path)
    registry, _ = operations.parse_registry(repository.read_snapshot(tmp_path))
    demo_folders = operations.DEMO_PATHS
    listed = [
        path
        for paths in documents.listings(registry).values()
        for path in paths
        if documents.is_under(path, demo_folders)
    ]
    assert listed
    workflows = {path.name for path in (tmp_path / ".github/workflows").iterdir()}

    assert manage.main(["--root", str(tmp_path), "demo", "clear", "--yes"]) == 0

    files = repository.read_snapshot(tmp_path)
    assert operations.validate(files) == []
    assert not (tmp_path / "domains" / demo).exists()
    assert not [name for name in files if demo in Path(name).parts]
    cleared, _ = operations.parse_registry(files)
    records, _ = operations.read_records(files, cleared)
    remaining = [path for paths in documents.listings(cleared).values() for path in paths]
    remaining += [path for record in records.values() for path in record]
    assert not [path for path in remaining if documents.is_under(path, demo_folders)]
    assert not (tmp_path / "_example-sops").exists()
    left = {path.name for path in (tmp_path / ".github/workflows").iterdir()}
    assert workflows - left == {"cleared-demo.yml"}
    assert not [
        name
        for name, text in files.items()
        if name.endswith(".md") and re.search(r"\]\([^)]*_example-sops", text)
    ]
    assert _generator(tmp_path) == before
    assert _fingerprint(tmp_path) == data


def test_the_tasks_can_be_cleared_with_the_demo(tmp_path: Path) -> None:
    """Clear a copy with its tasks: what is left is valid, well formed and names nothing gone."""
    registry, _ = operations.parse_registry(repository.read_snapshot(ROOT))
    if operations.DEMO_DOMAIN not in registry.domains:
        pytest.skip("the demo has been cleared")
    _copy_repository(tmp_path)
    before, data = _generator(tmp_path), _fingerprint(tmp_path)

    assert manage.main(["--root", str(tmp_path), "demo", "clear", "--tasks", "--yes"]) == 0

    files = repository.read_snapshot(tmp_path)
    assert operations.validate(files) == []
    gone = (*registry.tasks, *operations.TASK_PLATFORM_PATHS)
    assert not [path for path in gone if (tmp_path / path).exists()]
    modules = [Path(path).stem for path in operations.TASK_PLATFORM_PATHS if path.endswith(".py")]
    modules += [Path(path).name for path in operations.TASK_LIBRARIES]
    imports = re.compile(rf"^\s*(?:import|from) (?:{'|'.join(modules)})\b", re.MULTILINE)
    assert not [name for name, text in files.items() if imports.search(text)]
    links = re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", files["README.md"])
    assert not [link for link in links if not (tmp_path / link).exists()]
    # The test gate needs the copy's own environment, which CI makes.
    static = [gate for gate in check.FILE_GATES if gate.name != "pytest"]
    assert check.run_gates(static, tmp_path) == []
    assert _generator(tmp_path) == before
    assert _fingerprint(tmp_path) == data
