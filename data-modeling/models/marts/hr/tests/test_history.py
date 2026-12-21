"""The history marts must say exactly one thing about each person on each date."""

import duckdb


def test_each_employee_month_has_one_job_and_one_salary(
    warehouse: duckdb.DuckDBPyConnection,
) -> None:
    """At month end, or the last day employed, and the job agrees with the monthly fact."""
    rows, jobs, salaries, disagreeing = warehouse.execute(
        """
        with months as (
            select month_start, max(date_day) as month_end
            from main_marts.dim_date
            group by month_start
        ),
        dated as (
            select
                monthly.employee_id,
                monthly.month_start,
                monthly.job_code,
                least(months.month_end, coalesce(employee.termination_date, months.month_end))
                    as as_of
            from main_marts.fct_employee_month as monthly
            inner join months using (month_start)
            inner join main_marts.dim_employee as employee using (employee_id)
        ),
        with_job as (
            select dated.*, job.job_code as history_job_code
            from dated
            inner join main_marts.fct_job_assignment as job
                on
                    dated.employee_id = job.employee_id
                    and dated.as_of >= job.effective_date
                    and (job.next_effective_date is null or dated.as_of < job.next_effective_date)
        ),
        with_salary as (
            select dated.*
            from dated
            inner join main_marts.fct_compensation as pay
                on
                    dated.employee_id = pay.employee_id
                    and dated.as_of >= pay.effective_date
                    and (pay.next_effective_date is null or dated.as_of < pay.next_effective_date)
        )
        select
            (select count(*) from dated),
            (select count(distinct (employee_id, month_start)) from with_job),
            (select count(distinct (employee_id, month_start)) from with_salary),
            (select count(*) from with_job where job_code != history_job_code)
        """
    ).fetchone()
    matches = warehouse.execute(
        """
        select count(*)
        from main_marts.fct_compensation as first
        inner join main_marts.fct_compensation as second
            on
                first.employee_id = second.employee_id
                and first.compensation_id < second.compensation_id
                and first.effective_date < second.next_effective_date
                and second.effective_date < first.next_effective_date
        """
    ).fetchone()[0]

    assert rows == jobs == salaries
    assert disagreeing == 0
    assert matches == 0
