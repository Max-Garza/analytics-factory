"""The source documents match the definitions and live in their domain's folder."""

from pathlib import Path

import pytest
from analytics_core import find_repo_root
from data_generation import documentation
from data_generation.build import Data
from data_generation.organization import DEPARTMENTS
from data_generation.tables import SOURCES, TABLES

ROOT = find_repo_root(Path(__file__))


def test_committed_documents_are_up_to_date() -> None:
    """Checked while the demo is present; clearing it removes these documents."""
    if not (ROOT / "domains" / "hr").is_dir():
        pytest.skip("the demo has been cleared")
    assert documentation.stale(ROOT) == [], f"run '{documentation.REGENERATE}'"


def test_a_changed_or_missing_document_is_stale(tmp_path: Path) -> None:
    """Writing brings every document up to date, and an edit is noticed."""
    for domain in ("hr", "master"):
        (tmp_path / "domains" / domain).mkdir(parents=True)
    written = documentation.write_documents(tmp_path)
    assert len(written) == len(SOURCES)
    assert documentation.stale(tmp_path) == []
    written[0].write_text("edited", encoding="utf-8")
    assert documentation.stale(tmp_path) == [written[0]]


def test_an_absent_domain_gets_no_document(tmp_path: Path) -> None:
    """Sources of a domain that is not there are skipped, not recreated."""
    (tmp_path / "domains" / "master").mkdir(parents=True)
    written = documentation.write_documents(tmp_path)
    assert [path.parent.parent.name for path in written] == ["master"]
    assert not (tmp_path / "domains" / "hr").exists()


@pytest.mark.parametrize("source", SOURCES)
def test_every_table_and_column_is_listed(source: str) -> None:
    """The document covers each table of its source and each of their columns."""
    text = documentation.render(source)
    for table in (table for table in TABLES if table.source == source):
        assert f"### {table.name}" in text
        assert all(f"| `{column.name}` |" in text for column in table.columns)
    assert "Business owners" not in text and "@" not in text


def test_every_problem_is_described_where_it_occurs(small: Data) -> None:
    """Each problem in the answer key appears in its source's limitations."""
    for row in small["problem"]:
        assert row["problem"] in documentation.SOURCES[row["source"]].limitations, row


def test_the_master_data_document_names_every_department() -> None:
    """A planner can only notice a department that does not exist if the real ones are listed."""
    text = documentation.render("mdm")
    assert all(department.name in text for department in DEPARTMENTS)
