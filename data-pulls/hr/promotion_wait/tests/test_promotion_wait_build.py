"""On a real build, nobody may be missing from the list, and nobody may be on it wrongly."""

from pathlib import Path

import duckdb
from analytics_data.published import connect
from promotion_wait_pull import waiting
from promotion_wait_rules import cutoff


def test_list_matches_the_raw_hr_records(build_dir: Path) -> None:
    """Recomputed from the source tables in the warehouse, not from the marts the pull reads."""
    with connect(build_dir / "published") as connection:
        as_of = connection.execute("select max(date_day) from dim_date").fetchone()[0]
        listed = {row[0] for row in waiting(connection, as_of).fetchall()}
    with duckdb.connect(str(build_dir / "warehouse.duckdb"), read_only=True) as warehouse:
        expected = {
            row[0]
            for row in warehouse.execute(
                """
                select employee.employee_id
                from raw_hris.employee as employee
                left join raw_hris.termination as termination using (employee_id)
                left join raw_hris.job_assignment as promotion
                    on
                        employee.employee_id = promotion.employee_id
                        and promotion.change_reason = 'promotion'
                where
                    employee.hire_date <= $as_of
                    and (termination.termination_date is null
                        or termination.termination_date >= $as_of)
                group by employee.employee_id, employee.hire_date
                having coalesce(max(promotion.effective_date), employee.hire_date) <= $cutoff
                """,
                {"as_of": as_of, "cutoff": cutoff(as_of)},
            ).fetchall()
        }

    assert listed
    assert listed == expected
