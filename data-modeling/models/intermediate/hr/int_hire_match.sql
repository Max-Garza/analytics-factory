-- Links accepted offers to employment records. The two systems share no identifier, so each
-- rule accepts a pair only when it is the sole candidate on both sides.
with offers as (
    select
        application.application_id,
        application.offer_start_date,
        lower(trim(candidate.email)) as email,
        lower(trim(candidate.first_name)) as first_name,
        lower(trim(candidate.last_name)) as last_name
    from {{ ref('stg_ats__application') }} as application
    inner join {{ ref('stg_ats__candidate') }} as candidate
        on application.candidate_id = candidate.candidate_id
    where application.current_status = 'offer_accepted'
),

employees as (
    select
        employee_id,
        hire_date,
        lower(trim(personal_email)) as email,
        lower(trim(first_name)) as first_name,
        lower(trim(last_name)) as last_name
    from {{ ref('stg_hris__employee') }}
),

email_pairs as (
    select
        offers.application_id,
        employees.employee_id
    from offers
    inner join employees
        on
            offers.email = employees.email
            and employees.hire_date
            between offers.offer_start_date - 30 and offers.offer_start_date + 30
    qualify
        count(*) over (partition by offers.application_id) = 1
        and count(*) over (partition by employees.employee_id) = 1
),

name_pairs as (
    select
        offers.application_id,
        employees.employee_id
    from offers
    inner join employees
        on
            offers.first_name = employees.first_name
            and offers.last_name = employees.last_name
            and offers.offer_start_date = employees.hire_date
    where
        offers.application_id not in (select email_pairs.application_id from email_pairs)
        and employees.employee_id not in (select email_pairs.employee_id from email_pairs)
    qualify
        count(*) over (partition by offers.application_id) = 1
        and count(*) over (partition by employees.employee_id) = 1
)

select
    offers.application_id,
    coalesce(email_pairs.employee_id, name_pairs.employee_id) as employee_id,
    case
        when email_pairs.employee_id is not null then 'email'
        when name_pairs.employee_id is not null then 'name_and_start_date'
    end as match_method
from offers
left join email_pairs on offers.application_id = email_pairs.application_id
left join name_pairs on offers.application_id = name_pairs.application_id
