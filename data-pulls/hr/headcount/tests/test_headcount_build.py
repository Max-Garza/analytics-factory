"""On a real build, the pull must count what Cube counts."""

from collections.abc import Callable
from pathlib import Path

from analytics_data.published import connect
from headcount_pull import roster


def test_every_month_end_matches_cube(
    build_dir: Path, cube_query: Callable[[dict], list[dict]]
) -> None:
    """The same number everywhere."""
    served = {
        row["workforce_overview.month.month"][:10]: round(
            float(row["workforce_overview.headcount"])
        )
        for row in cube_query(
            {
                "measures": ["workforce_overview.headcount"],
                "timeDimensions": [
                    {"dimension": "workforce_overview.month", "granularity": "month"}
                ],
            }
        )
    }
    with connect(build_dir / "published") as connection:
        month_ends = connection.execute(
            "select month_start, max(date_day) from dim_date group by month_start"
        ).fetchall()
        pulled = {
            start.isoformat()[:10]: len(roster(connection, end).fetchall())
            for start, end in month_ends
        }

    assert pulled == served
