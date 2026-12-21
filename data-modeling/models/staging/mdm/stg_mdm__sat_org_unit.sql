select
    org_unit_hk,
    load_date,
    name as org_unit_name,
    unit_type,
    status as org_unit_status
from {{ source('mdm', 'sat_org_unit') }}
