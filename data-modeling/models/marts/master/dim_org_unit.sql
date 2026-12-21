select
    org_unit_code,
    org_unit_name,
    unit_type,
    is_retired,
    parent_org_unit_code,
    department_code,
    department_name
from {{ ref('int_org_unit') }}
