{# The build stops, naming the spelling, rather than leaving a location blank. #}
{% macro resolve_location(location_code, location_text) %}
    case
        when {{ location_code }} is null
            then error('unknown location spelling: ' || coalesce({{ location_text }}, '(empty)'))
        else {{ location_code }}
    end
{% endmacro %}
