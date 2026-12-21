-- One row per application with the first time it reached each stage.
select
    application_id,
    min(event_at) filter (where event_type = 'screened') as screened_at,
    min(event_at) filter (where event_type = 'interview_scheduled') as interview_scheduled_at,
    min(event_at) filter (where event_type = 'interviewed') as interviewed_at,
    min(event_at) filter (where event_type = 'offer_extended') as offer_extended_at,
    min(event_at) filter (where event_type = 'offer_accepted') as offer_accepted_at,
    min(event_at) filter (where event_type = 'offer_declined') as offer_declined_at,
    min(event_at) filter (where event_type = 'rejected') as rejected_at,
    min(event_at) filter (where event_type = 'withdrawn') as withdrawn_at
from {{ ref('stg_ats__application_event') }}
group by application_id
