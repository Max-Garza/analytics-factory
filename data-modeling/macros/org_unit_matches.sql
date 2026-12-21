{% test org_unit_matches(model, column_name, units, condition) %}
    -- Codes that name no org unit, or one that does not meet the condition.
    select seed.{{ column_name }}
    from {{ model }} as seed
    left join {{ units }} as unit
        on seed.{{ column_name }} = unit.org_unit_code
    where
        seed.{{ column_name }} is not null
        and (unit.org_unit_code is null or not ({{ condition }}))
{% endtest %}
