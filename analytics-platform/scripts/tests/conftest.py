"""A small, made-up repository for the registry tests.

The domain and task names are invented, so that nothing here counts as a reference to a real
domain or task folder.
"""

from collections.abc import Callable

import pytest
import templates

DOMAINS = """\
# Kept comment.
platform_owners:
  - "@platform"
domains:
  master:
    name: Master data
    description: Shared concepts.
    business_owners:
      - role: Data lead
        name: Data Person
        email: data@example.com
    code_owners:
      - "@master-owner"
    reserved: true
  alpha:
    name: Alpha
    description: The first domain.  # kept too
    business_owners:
      - role: Alpha lead
        name: Alpha Person
        email: alpha@example.com
    code_owners:
      - "@alpha-owner"
"""

TASKS = """\
tasks:
  reports:
    domain_folders:
      - .
  apps:
    domain_folders:
      - screens
  loads:
    domain_folders: []
    source_folders:
      - feeds
"""


def _make_files(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a consistent snapshot, without code owners, plus any extra files."""
    files = {"domains/registry.yml": DOMAINS, "tasks/registry.yml": TASKS}
    for slug, name in (("master", "Master data"), ("alpha", "Alpha")):
        files |= templates.domain_documents(slug, name)
        for location in ("reports", "apps/screens"):
            folder = f"{location}/{slug}"
            files[f"{folder}/README.md"] = templates.domain_folder_readme(folder, slug, name)
    for slug in ("reports", "apps", "loads"):
        files[f"{slug}/README.md"] = f"# {slug}\n"
        files[f"tasks/{slug}/README.md"] = templates.task_document(slug, slug)
    return files | (extra or {})


@pytest.fixture
def make_files() -> Callable[..., dict[str, str]]:
    """Build a consistent snapshot, without code owners, plus any extra files."""
    return _make_files


@pytest.fixture
def snapshot() -> dict[str, str]:
    """A consistent snapshot of the made-up repository."""
    return _make_files()
