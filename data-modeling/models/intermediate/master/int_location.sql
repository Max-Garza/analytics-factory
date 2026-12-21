select
    hub.location_code,
    attributes.location_name,
    attributes.is_remote
from {{ ref('stg_mdm__hub_location') }} as hub
inner join {{ ref('stg_mdm__sat_location') }} as attributes
    on hub.location_hk = attributes.location_hk
qualify row_number() over (partition by hub.location_hk order by attributes.load_date desc) = 1
