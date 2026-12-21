select
    job_code,
    job_title,
    job_family,
    job_level,
    pay_band_min,
    pay_band_max
from {{ ref('stg_hris__job_profile') }}
