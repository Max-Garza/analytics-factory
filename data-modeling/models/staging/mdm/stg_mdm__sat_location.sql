select
    location_hk,
    load_date,
    name as location_name,
    is_remote
from {{ source('mdm', 'sat_location') }}
