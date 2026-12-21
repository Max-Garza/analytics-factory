"""The engine over a real build."""

from collections.abc import Callable
from pathlib import Path

import pandas as pd
from analytics_data.published import read_published
from flag_rules import flags
from flag_run import INPUTS, run


def test_later_entries_change_nothing(build_dir: Path) -> None:
    """Flags from all the data equal flags from only what had been entered by the date."""
    marts = {name: read_published(name, build_dir / "published") for name in INPUTS}
    on = pd.Timestamp("2025-07-01")
    cut = dict(marts)
    for name in ("fct_job_assignment", "fct_compensation"):
        cut[name] = marts[name][pd.to_datetime(marts[name]["entered_date"]) <= on]

    assert len(cut["fct_job_assignment"]) < len(marts["fct_job_assignment"])
    pd.testing.assert_frame_equal(flags(on, *marts.values()), flags(on, *cut.values()))


def test_list_matches_cube_headcount_and_scores_each_date(
    build_dir: Path, cube_query: Callable[[dict], list[dict]]
) -> None:
    """Everyone counted at the last month end is flagged once."""
    target, scores, unscored = run(build_dir / "published", None)
    listing = pd.read_csv(target)
    month = {"dimension": "workforce_overview.month", "granularity": "month"}
    query = {"measures": ["workforce_overview.headcount"], "timeDimensions": [month]}
    latest = max(cube_query(query), key=lambda row: row["workforce_overview.month.month"])

    assert listing["employee_id"].is_unique
    assert len(listing) == round(float(latest["workforce_overview.headcount"]))
    assert unscored == []
    assert scores["as_of"].nunique() == 4
