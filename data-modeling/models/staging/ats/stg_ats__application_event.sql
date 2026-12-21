select
    event_id,
    application_id,
    event_type,
    event_at
from {{ source('ats', 'application_event') }}
