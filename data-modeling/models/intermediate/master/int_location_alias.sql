-- Every spelling people type, lower case and trimmed. Add a row when a new one appears.
with other_spellings (location_text, location_code) as (
    values
        ('veltmoor hq', 'LOC-VEL'),
        ('veltmor', 'LOC-VEL'),
        ('quill brook', 'LOC-QUI'),
        ('oster fell', 'LOC-OST'),
        ('osterfel', 'LOC-OST'),
        ('brackmere office', 'LOC-BRA'),
        ('wfh', 'LOC-REM'),
        ('home based', 'LOC-REM')
)

select
    lower(trim(location_name)) as location_text,
    location_code
from {{ ref('int_location') }}
union all
select
    location_text,
    location_code
from other_spellings
