-- One row per employment record and month it covered, from the first month of the calendar
-- to the last. Job details are those in force at month end, or on the last day employed.
with months as (
    select
        month_start,
        max(date_day) as month_end
    from {{ ref('dim_date') }}
    group by month_start
),

employee_months as (
    select
        employment.employee_id,
        months.month_start,
        months.month_end,
        employment.hire_date,
        employment.termination_date,
        employment.termination_type,
        least(months.month_end, coalesce(employment.termination_date, months.month_end))
            as as_of_date
    from {{ ref('int_employment') }} as employment
    inner join months
        on
            employment.hire_date <= months.month_end
            and (
                employment.termination_date is null
                or employment.termination_date >= months.month_start
            )
)

select
    employee_months.employee_id,
    employee_months.month_start,
    history.org_unit_code,
    history.job_code,
    history.location_code,
    employee_months.termination_date is null
    or employee_months.termination_date >= employee_months.month_end as is_active_at_month_end,
    employee_months.hire_date >= employee_months.month_start as is_hire,
    coalesce(employee_months.termination_date <= employee_months.month_end, false) as is_exit,
    coalesce(
        employee_months.termination_date <= employee_months.month_end
        and employee_months.termination_type = 'voluntary',
        false
    ) as is_voluntary_exit
from employee_months
left join {{ ref('int_assignment_history') }} as history
    on
        employee_months.employee_id = history.employee_id
        and employee_months.as_of_date >= history.effective_date
        and (
            history.next_effective_date is null
            or employee_months.as_of_date < history.next_effective_date
        )
