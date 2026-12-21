select
    org_parent_hk,
    child_org_unit_hk,
    parent_org_unit_hk,
    load_date,
    record_source
from {{ source('mdm', 'link_org_unit_parent') }}
