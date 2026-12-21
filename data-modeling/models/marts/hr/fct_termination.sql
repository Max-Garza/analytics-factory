select
    employment.employee_id,
    employment.termination_date,
    employment.termination_type,
    employment.reason_code,
    history.org_unit_code,
    history.job_code,
    history.location_code,
    cast(date_trunc('month', employment.termination_date) as date) as month_start,
    date_diff('month', employment.hire_date, employment.termination_date) as tenure_months
from {{ ref('int_employment') }} as employment
left join {{ ref('int_assignment_history') }} as history
    on
        employment.employee_id = history.employee_id
        and employment.termination_date >= history.effective_date
        and (
            history.next_effective_date is null
            or employment.termination_date < history.next_effective_date
        )
where employment.termination_date is not null
