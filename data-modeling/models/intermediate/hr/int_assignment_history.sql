-- One row per job state, in force from effective_date until next_effective_date. Of two
-- changes effective the same day, the later row wins. A retired org unit code typed on a
-- state that began after the unit was retired is replaced by its successor, if one is mapped.
with assignments as (
    select
        *,
        lead(effective_date) over (
            partition by employee_id order by effective_date, assignment_id
        ) as next_effective_date
    from {{ ref('stg_hris__job_assignment') }}
)

select
    assignments.assignment_id,
    assignments.employee_id,
    assignments.effective_date,
    assignments.next_effective_date,
    assignments.entered_date,
    coalesce(successor.successor_org_unit_code, assignments.org_unit_code) as org_unit_code,
    assignments.org_unit_code as recorded_org_unit_code,
    assignments.job_code,
    assignments.manager_employee_id,
    assignments.change_reason,
    {{ resolve_location('spelling.location_code', 'assignments.location_text') }} as location_code
from assignments
left join {{ ref('int_location_alias') }} as spelling
    on lower(trim(assignments.location_text)) = spelling.location_text
left join {{ ref('int_org_unit_successor') }} as successor
    on
        assignments.org_unit_code = successor.retired_org_unit_code
        and assignments.effective_date >= successor.retired_date
