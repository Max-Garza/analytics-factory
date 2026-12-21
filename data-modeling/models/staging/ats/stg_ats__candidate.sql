select
    candidate_id,
    first_name,
    last_name,
    email,
    created_at
from {{ source('ats', 'candidate') }}
