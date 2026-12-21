select
    job_code,
    job_title,
    job_family,
    job_level,
    pay_band_min,
    pay_band_max
from {{ source('hris', 'job_profile') }}
