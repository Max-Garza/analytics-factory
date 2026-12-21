-- Everyone employed on the date in the as_of variable, with their job that day. No names or pay.
select
    employee.employee_id,
    employee.hire_date,
    job.job_code,
    job.job_title,
    job.job_level,
    unit.department_name,
    state.org_unit_code,
    unit.org_unit_name as team_name,
    place.location_name,
    state.manager_employee_id
from dim_employee as employee
inner join fct_job_assignment as state
    on
        employee.employee_id = state.employee_id
        and state.effective_date <= getvariable('as_of')
        and (state.next_effective_date is null or getvariable('as_of') < state.next_effective_date)
inner join dim_job as job on state.job_code = job.job_code
inner join dim_org_unit as unit on state.org_unit_code = unit.org_unit_code
inner join dim_location as place on state.location_code = place.location_code
where
    employee.hire_date <= getvariable('as_of')
    and (employee.termination_date is null or employee.termination_date >= getvariable('as_of'))
order by employee.employee_id
