select
    org_unit_hk,
    org_unit_code,
    load_date,
    record_source
from {{ source('mdm', 'hub_org_unit') }}
