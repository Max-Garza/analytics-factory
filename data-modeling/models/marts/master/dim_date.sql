-- Its last day is the end of the data: models take "today" from here, never from the clock.
select
    date_day,
    calendar_year,
    calendar_quarter,
    calendar_month,
    weekday_name,
    is_weekend,
    is_company_holiday,
    cast(date_trunc('month', date_day) as date) as month_start,
    date_day = last_day(date_day) as is_month_end
from {{ ref('stg_mdm__calendar') }}
