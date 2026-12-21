select
    employee_id,
    termination_date,
    termination_type,
    reason_code
from {{ source('hris', 'termination') }}
