"""On a real build, the workbook's figures must be Cube's."""

from collections.abc import Callable
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from headcount_report import run

VIEW = "workforce_overview"


def test_workbook_matches_cube_and_names_no_one(
    build_dir: Path, cube_query: Callable[[dict], list[dict]], tmp_path: Path
) -> None:
    """Department figures for the last month, against a query of their own."""
    published = build_dir / "published"
    calendar = pd.read_parquet(published / "dim_date.parquet")
    month = pd.Period(calendar["date_day"].max(), "M")
    employees = pd.read_parquet(published / "dim_employee.parquet")
    day = month.end_time.normalize()
    left = pd.to_datetime(employees["termination_date"])
    employed = employees[
        (pd.to_datetime(employees["hire_date"]) <= day) & (left.isna() | (left >= day))
    ]
    # The list is the rule engine's to write; the report only needs one row per person.
    folder = tmp_path / "predictions" / "attrition"
    folder.mkdir(parents=True)
    employed[["employee_id"]].assign(department_name="A", location_name="Here", level="low").to_csv(
        folder / f"flags_{month.end_time.date()}.csv", index=False
    )

    _, target = run(tmp_path, None, cube_query)

    served = cube_query(
        {
            "measures": [f"{VIEW}.headcount", f"{VIEW}.hires", f"{VIEW}.exits"],
            "dimensions": [f"{VIEW}.department_name"],
            "timeDimensions": [
                {
                    "dimension": f"{VIEW}.month",
                    "dateRange": [f"{month}-01", str(month.end_time.date())],
                }
            ],
        }
    )
    book = openpyxl.load_workbook(target)
    written = {row[0]: list(row[1:]) for row in book["Departments"].iter_rows(2, values_only=True)}
    expected = {
        row[f"{VIEW}.department_name"]: [
            float(row[f"{VIEW}.{name}"] or 0) for name in ("headcount", "hires", "exits")
        ]
        for row in served
    }
    assert written.keys() == expected.keys()
    for department, figures in expected.items():
        assert written[department] == pytest.approx(figures), department
    identifiers = set(employees["employee_id"])
    values = {c.value for sheet in book for line in sheet.iter_rows() for c in line}
    assert not identifiers & values
