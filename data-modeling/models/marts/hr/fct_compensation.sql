-- One row per salary of an employment record, in force from effective_date until
-- next_effective_date. Of two effective the same day, the later entry wins.
select
    compensation_id,
    employee_id,
    effective_date,
    entered_date,
    annual_salary,
    currency,
    change_reason,
    lead(effective_date) over (
        partition by employee_id order by effective_date, compensation_id
    ) as next_effective_date
from {{ ref('stg_hris__compensation') }}
