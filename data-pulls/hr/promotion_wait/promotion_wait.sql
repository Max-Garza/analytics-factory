-- Everyone employed on the as_of date whose wait for a promotion started on or before the cutoff
-- date, with their latest department, job title and manager. No names or pay.
select
    employee.employee_id,
    unit.department_name,
    job.job_title,
    employee.manager_employee_id,
    wait.last_promotion_date,
    wait.wait_start_date
from dim_employee as employee
inner join fct_promotion_wait as wait on employee.employee_id = wait.employee_id
inner join dim_org_unit as unit on employee.org_unit_code = unit.org_unit_code
inner join dim_job as job on employee.job_code = job.job_code
where
    employee.hire_date <= getvariable('as_of')
    and (employee.termination_date is null or employee.termination_date >= getvariable('as_of'))
    and wait.wait_start_date <= getvariable('cutoff')
order by employee.employee_id
