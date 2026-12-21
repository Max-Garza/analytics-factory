select
    requisition_id,
    org_unit_code,
    job_code,
    location as location_text,
    opened_date,
    closed_date,
    status as requisition_status
from {{ source('ats', 'requisition') }}
