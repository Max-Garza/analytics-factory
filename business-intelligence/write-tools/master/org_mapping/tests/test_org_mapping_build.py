"""The tool runs on what the pipeline actually publishes."""

from pathlib import Path

import pytest
from analytics_data.published import read_published
from org_mapping_rules import retired_teams
from streamlit.testing.v1 import AppTest

APP = Path(__file__).parents[1] / "app.py"


def test_lists_the_published_retired_teams(
    build_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every retired team of the build is offered for mapping."""
    monkeypatch.setenv("ANALYTICS_PUBLISHED", str(build_dir / "published"))
    monkeypatch.setenv("ANALYTICS_ORG_MAPPING", str(tmp_path / "mapping.csv"))
    units = read_published("dim_org_unit", build_dir / "published")

    at = AppTest.from_file(str(APP), default_timeout=60).run()

    assert not at.exception
    listed = at.data_editor[0].value["Retired code"].tolist()
    assert listed == retired_teams(units)["org_unit_code"].tolist() != []
