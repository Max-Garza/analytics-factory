"""The promotion wait must agree with the job history in the source system."""

import duckdb


def test_wait_starts_at_the_last_promotion_or_the_hire_date(
    warehouse: duckdb.DuckDBPyConnection,
) -> None:
    """Every employment record has one row, recomputed from the raw records."""
    rows = warehouse.execute(
        """
        with expected as (
            select
                employee.employee_id,
                max(assignment.effective_date) as last_promotion_date,
                coalesce(max(assignment.effective_date), employee.hire_date) as wait_start_date
            from raw_hris.employee as employee
            left join raw_hris.job_assignment as assignment
                on
                    employee.employee_id = assignment.employee_id
                    and assignment.change_reason = 'promotion'
            group by employee.employee_id, employee.hire_date
        )
        select employee_id, expected.wait_start_date, actual.wait_start_date
        from expected
        full join main_marts.fct_promotion_wait as actual using (employee_id)
        where
            expected.wait_start_date is distinct from actual.wait_start_date
            or expected.last_promotion_date is distinct from actual.last_promotion_date
        """
    ).fetchall()

    assert rows == []


def test_some_records_are_promoted_and_some_are_not(
    warehouse: duckdb.DuckDBPyConnection,
) -> None:
    """Both branches of the rule are exercised, so the first test cannot pass vacuously."""
    promoted, never_promoted = warehouse.execute(
        """
        select
            count(*) filter (where last_promotion_date is not null),
            count(*) filter (where last_promotion_date is null)
        from main_marts.fct_promotion_wait
        """
    ).fetchone()

    assert promoted > 0
    assert never_promoted > 0
