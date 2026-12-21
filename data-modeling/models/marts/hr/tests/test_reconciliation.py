"""The workforce and hiring marts must agree with the source records."""

import duckdb


def test_month_end_headcount_matches_employment_records(
    warehouse: duckdb.DuckDBPyConnection,
) -> None:
    """Every month of the calendar agrees."""
    rows = warehouse.execute(
        """
        with months as (
            select month_start, max(date_day) as month_end
            from main_marts.dim_date
            group by month_start
        ),
        expected as (
            select
                months.month_start,
                count(*) as headcount
            from months
            inner join raw_hris.employee as employee on employee.hire_date <= months.month_end
            left join raw_hris.termination as termination
                on employee.employee_id = termination.employee_id
            where
                termination.termination_date is null
                or termination.termination_date >= months.month_end
            group by months.month_start
        ),
        actual as (
            select month_start, count(*) filter (where is_active_at_month_end) as headcount
            from main_marts.fct_employee_month
            group by month_start
        )
        select month_start, expected.headcount, actual.headcount
        from expected
        full join actual using (month_start)
        """
    ).fetchall()

    assert len(rows) == 59  # 2022-01 to 2026-11
    assert [row for row in rows if row[1] != row[2]] == []


def test_exits_and_hires_match_source_records(warehouse: duckdb.DuckDBPyConnection) -> None:
    """Totals across months equal the records dated in the period."""
    period = "between date '2022-01-01' and (select max(date_day) from main_marts.dim_date)"
    one = lambda sql: warehouse.execute(sql).fetchone()[0]  # noqa: E731
    exits = one(f"select count(*) from raw_hris.termination where termination_date {period}")
    hires = one(f"select count(*) from raw_hris.employee where hire_date {period}")

    assert one("select count(*) from main_marts.fct_employee_month where is_exit") == exits
    assert one("select count(*) from main_marts.fct_termination") == exits
    assert one("select count(*) from main_marts.fct_employee_month where is_hire") == hires


def test_accepted_offers_without_a_record_stay_visible(
    warehouse: duckdb.DuckDBPyConnection,
) -> None:
    """Every accepted offer is hired, not started or awaiting its start."""
    accepted, listed, not_started = warehouse.execute(
        """
        select
            count(*) filter (where current_status = 'offer_accepted'),
            count(*) filter (where outcome in ('hired', 'not_started', 'awaiting_start')),
            count(*) filter (where outcome = 'not_started')
        from main_marts.fct_application
        inner join raw_ats.application using (application_id)
        """
    ).fetchone()

    assert accepted == listed
    assert not_started > 0
