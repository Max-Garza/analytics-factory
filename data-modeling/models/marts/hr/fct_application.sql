-- One row per application. A person may have several, under several candidate profiles.
with data_end as (
    select max(date_day) as end_date
    from {{ ref('dim_date') }}
),

applications as (
    select
        application.application_id,
        application.candidate_id,
        application.requisition_id,
        application.source_channel,
        application.applied_at,
        application.current_status,
        application.offer_start_date,
        coalesce(successor.successor_org_unit_code, requisition.org_unit_code)
            as org_unit_code,
        requisition.job_code,
        {{ resolve_location('spelling.location_code', 'requisition.location_text') }}
            as location_code
    from {{ ref('stg_ats__application') }} as application
    inner join {{ ref('stg_ats__requisition') }} as requisition
        on application.requisition_id = requisition.requisition_id
    left join {{ ref('int_location_alias') }} as spelling
        on lower(trim(requisition.location_text)) = spelling.location_text
    left join {{ ref('int_org_unit_successor') }} as successor
        on
            requisition.org_unit_code = successor.retired_org_unit_code
            and requisition.opened_date >= successor.retired_date
)

select
    applications.application_id,
    applications.candidate_id,
    applications.requisition_id,
    applications.org_unit_code,
    applications.job_code,
    applications.location_code,
    applications.source_channel,
    applications.applied_at,
    stage_times.screened_at,
    stage_times.interview_scheduled_at,
    stage_times.interviewed_at,
    stage_times.offer_extended_at,
    stage_times.offer_accepted_at,
    stage_times.offer_declined_at,
    stage_times.rejected_at,
    stage_times.withdrawn_at,
    applications.offer_start_date,
    hire_match.employee_id,
    employment.hire_date,
    cast(date_trunc('month', applications.applied_at) as date) as applied_month,
    case
        when stage_times.offer_accepted_at is not null then 'offer_accepted'
        when stage_times.offer_extended_at is not null then 'offer_extended'
        when stage_times.interviewed_at is not null then 'interviewed'
        when stage_times.interview_scheduled_at is not null then 'interview_scheduled'
        when stage_times.screened_at is not null then 'screened'
        else 'applied'
    end as furthest_stage,
    case
        when applications.current_status = 'offer_accepted' and hire_match.employee_id is not null
            then 'hired'
        when
            applications.current_status = 'offer_accepted'
            and applications.offer_start_date > data_end.end_date
            then 'awaiting_start'
        when applications.current_status = 'offer_accepted' then 'not_started'
        when applications.current_status in ('offer_declined', 'rejected', 'withdrawn')
            then applications.current_status
        else 'open'
    end as outcome,
    date_diff('day', cast(applications.applied_at as date), employment.hire_date)
        as days_to_hire
from applications
cross join data_end
left join {{ ref('int_application_stage') }} as stage_times
    on applications.application_id = stage_times.application_id
left join {{ ref('int_hire_match') }} as hire_match
    on applications.application_id = hire_match.application_id
left join {{ ref('int_employment') }} as employment
    on hire_match.employee_id = employment.employee_id
