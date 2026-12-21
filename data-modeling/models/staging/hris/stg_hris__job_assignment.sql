select
    assignment_id,
    employee_id,
    effective_date,
    entered_date,
    org_unit_code,
    job_code,
    manager_employee_id,
    work_location as location_text,
    change_reason
from {{ source('hris', 'job_assignment') }}
