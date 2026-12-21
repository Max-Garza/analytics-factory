select
    location_hk,
    location_code,
    load_date,
    record_source
from {{ source('mdm', 'hub_location') }}
