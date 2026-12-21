-- Each mapped retired unit, its successor and the first day the retired code was wrong to use.
with retirements as (
    select
        link.child_org_unit_hk as org_unit_hk,
        cast(max(history.effective_to) + interval 1 day as date) as retired_date
    from {{ ref('stg_mdm__link_org_unit_parent') }} as link
    inner join {{ ref('stg_mdm__sat_org_unit_parent') }} as history
        on link.org_parent_hk = history.org_parent_hk
    group by link.child_org_unit_hk
)

select
    successors.retired_org_unit_code,
    successors.successor_org_unit_code,
    retirements.retired_date
from {{ ref('org_unit_successor') }} as successors
inner join {{ ref('stg_mdm__hub_org_unit') }} as hub
    on successors.retired_org_unit_code = hub.org_unit_code
left join retirements on hub.org_unit_hk = retirements.org_unit_hk
