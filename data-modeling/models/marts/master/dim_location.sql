select
    location_code,
    location_name,
    is_remote
from {{ ref('int_location') }}
