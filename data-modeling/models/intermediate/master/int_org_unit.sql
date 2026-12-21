-- The current state of every org unit that has ever existed, retired ones included.
with attributes as (
    select
        org_unit_hk,
        org_unit_name,
        unit_type,
        org_unit_status
    from {{ ref('stg_mdm__sat_org_unit') }}
    qualify row_number() over (partition by org_unit_hk order by load_date desc) = 1
),

parents as (
    select
        link.child_org_unit_hk,
        link.parent_org_unit_hk
    from {{ ref('stg_mdm__link_org_unit_parent') }} as link
    inner join {{ ref('stg_mdm__sat_org_unit_parent') }} as history
        on link.org_parent_hk = history.org_parent_hk
    qualify row_number() over (
        partition by link.child_org_unit_hk order by history.effective_from desc
    ) = 1
),

units as (
    select
        hub.org_unit_hk,
        hub.org_unit_code,
        attributes.org_unit_name,
        attributes.unit_type,
        attributes.org_unit_status,
        parents.parent_org_unit_hk
    from {{ ref('stg_mdm__hub_org_unit') }} as hub
    inner join attributes on hub.org_unit_hk = attributes.org_unit_hk
    left join parents on hub.org_unit_hk = parents.child_org_unit_hk
)

select
    units.org_unit_code,
    units.org_unit_name,
    units.unit_type,
    parent.org_unit_code as parent_org_unit_code,
    units.org_unit_status = 'retired' as is_retired,
    case units.unit_type
        when 'team' then parent.org_unit_code
        when 'department' then units.org_unit_code
    end as department_code,
    case units.unit_type
        when 'team' then parent.org_unit_name
        when 'department' then units.org_unit_name
    end as department_name
from units
left join units as parent on units.parent_org_unit_hk = parent.org_unit_hk
