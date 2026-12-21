select
    org_parent_hk,
    effective_from,
    effective_to
from {{ source('mdm', 'sat_org_unit_parent') }}
