-- One row per employment record: someone who returns has more than one.
with latest_assignment as (
    select *
    from {{ ref('int_assignment_history') }}
    where next_effective_date is null
),

hires as (
    select
        employee_id,
        application_id
    from {{ ref('int_hire_match') }}
    where employee_id is not null
)

select
    employment.employee_id,
    employment.hire_date,
    employment.termination_date,
    latest_assignment.org_unit_code,
    latest_assignment.job_code,
    latest_assignment.location_code,
    latest_assignment.manager_employee_id,
    hires.application_id,
    employment.termination_date is null as is_active
from {{ ref('int_employment') }} as employment
inner join latest_assignment on employment.employee_id = latest_assignment.employee_id
left join hires on employment.employee_id = hires.employee_id
