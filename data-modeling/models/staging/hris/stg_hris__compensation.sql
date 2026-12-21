select
    compensation_id,
    employee_id,
    effective_date,
    entered_date,
    annual_salary,
    currency,
    change_reason
from {{ source('hris', 'compensation') }}
