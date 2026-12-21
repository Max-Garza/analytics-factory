select
    employee_id,
    first_name,
    last_name,
    personal_email,
    work_email,
    hire_date,
    employment_status
from {{ source('hris', 'employee') }}
