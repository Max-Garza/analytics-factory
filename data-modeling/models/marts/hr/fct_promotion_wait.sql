-- One row per employment record, with the date its wait for a promotion started: the latest
-- promotion's effective date, or the hire date for a record never promoted. A change of manager
-- or a reorganization is not a promotion.
with last_promotion as (
    select
        employee_id,
        max(effective_date) as last_promotion_date
    from {{ ref('fct_job_assignment') }}
    where change_reason = 'promotion'
    group by employee_id
)

select
    employee.employee_id,
    last_promotion.last_promotion_date,
    coalesce(last_promotion.last_promotion_date, employee.hire_date) as wait_start_date
from {{ ref('dim_employee') }} as employee
left join last_promotion on employee.employee_id = last_promotion.employee_id
