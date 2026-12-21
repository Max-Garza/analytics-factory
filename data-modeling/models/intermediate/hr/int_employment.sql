-- One row per employment record, with how it ended if it has.
select
    employee.employee_id,
    employee.hire_date,
    termination.termination_date,
    termination.termination_type,
    termination.reason_code
from {{ ref('stg_hris__employee') }} as employee
left join {{ ref('stg_hris__termination') }} as termination
    on employee.employee_id = termination.employee_id
