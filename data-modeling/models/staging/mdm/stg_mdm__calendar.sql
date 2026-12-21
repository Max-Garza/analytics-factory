select
    date as date_day,
    year as calendar_year,
    quarter as calendar_quarter,
    month as calendar_month,
    weekday as weekday_name,
    is_weekend,
    is_company_holiday
from {{ source('mdm', 'calendar') }}
