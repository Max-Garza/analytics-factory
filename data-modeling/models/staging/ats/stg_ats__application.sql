select
    application_id,
    candidate_id,
    requisition_id,
    source_channel,
    applied_at,
    current_status,
    offer_start_date
from {{ source('ats', 'application') }}
