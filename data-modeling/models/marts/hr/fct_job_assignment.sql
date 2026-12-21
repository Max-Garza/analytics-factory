-- One row per job state of an employment record, in force from effective_date until
-- next_effective_date. entered_date says when it became known.
select
    assignment_id,
    employee_id,
    effective_date,
    next_effective_date,
    entered_date,
    org_unit_code,
    job_code,
    location_code,
    manager_employee_id,
    change_reason
from {{ ref('int_assignment_history') }}
