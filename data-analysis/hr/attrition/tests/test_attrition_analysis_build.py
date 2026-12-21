"""The analysis runs on a real build and gives the same tables each time."""

from pathlib import Path

import duckdb
from attrition_analysis import run


def test_runs_repeatably_and_accounts_for_every_exit(build_dir: Path) -> None:
    """Each factor table covers the same person-months and exits."""
    published = build_dir / "published"

    folder = run(published)
    first = {file.name: file.read_bytes() for file in folder.glob("*.csv")}
    second = {file.name: file.read_bytes() for file in run(published).glob("*.csv")}

    assert first == second
    assert (folder / "drivers.png").stat().st_size > 0
    totals = {
        duckdb.sql(
            "select sum(person_months), sum(exits) "
            f"from read_csv('{(folder / f'{name}.csv').as_posix()}')"
        ).fetchall()[0]
        for name in ("tenure", "pay_position", "promotion_wait", "manager_change")
    }
    expected = duckdb.sql(
        f"""
        select count(*), count(*) filter (where is_voluntary_exit)
        from read_parquet('{(published / "fct_employee_month.parquet").as_posix()}')
        inner join read_parquet('{(published / "dim_employee.parquet").as_posix()}')
            using (employee_id)
        where month_start <= date '2024-12-01' and hire_date <= month_start
        """
    ).fetchall()[0]
    assert totals == {expected}
