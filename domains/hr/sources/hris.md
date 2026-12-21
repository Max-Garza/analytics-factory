# HR information system (HRIS)

<!-- Generated: edit the generator, then run `uv run python -m data_generation docs`. -->

Owners are listed in the [domain registry](../../registry.yml).

## What it is

The system of record for employment, jobs, pay and exits, in normalized tables. Job and salary history are effective-dated. The data is one snapshot taken on 2026-11-30.

## How records come to be

HR staff key a record when someone is hired, changes job or manager, gets a new salary or leaves. The effective date says when it applied; the entered date says when it was typed.

## Known limitations

- Someone who returns gets a new `employee_id`, so one person can have several records.
- No identifier is shared with the applicant tracking system, and the home email of a hire is sometimes different or missing.
- Many terminations have no `reason_code`.
- Many others say only `OTHER` or `PERSONAL`.
- Some job changes are entered weeks after they took effect, so a report run at the time would have missed them.
- Some rows use an org unit code retired by the reorganization.
- `work_location` is free text with several spellings per place.
- History before 2022 was migrated: managers on those rows are not reliable.

## Tables

Files are in `data/landing/hris/` after running the generator.

### employee

One row per employment record. Key: `employee_id`.

| Column | Type | Description |
|---|---|---|
| `employee_id` | text | Identifier of the employment record. |
| `first_name` | text | First name. |
| `last_name` | text | Last name. |
| `personal_email` | text | Home email, if given. |
| `work_email` | text | Company email. |
| `hire_date` | date | First day of this employment. |
| `employment_status` | text | active or terminated. |

### job_profile

Jobs and their pay bands. Key: `job_code`.

| Column | Type | Description |
|---|---|---|
| `job_code` | text | Job identifier. |
| `job_title` | text | Title. |
| `job_family` | text | Group of related jobs. |
| `job_level` | integer | 1 (entry) to 4 (lead). |
| `pay_band_min` | integer | Lowest annual salary of the band. |
| `pay_band_max` | integer | Highest annual salary of the band. |

### job_assignment

Effective-dated job history. Key: `assignment_id`.

| Column | Type | Description |
|---|---|---|
| `assignment_id` | text | Row identifier; for one employee, later changes have higher ids. |
| `employee_id` | text | Refers to employee. |
| `effective_date` | date | When the change took effect. |
| `entered_date` | date | When it was typed into the system. |
| `org_unit_code` | text | Org unit, by master data code. |
| `job_code` | text | Refers to job_profile. |
| `manager_employee_id` | text | Manager's employee_id; empty for managers. |
| `work_location` | text | Location as typed. |
| `change_reason` | text | hire, promotion, manager_change or reorganization. |

### compensation

Effective-dated salary history. Key: `compensation_id`.

| Column | Type | Description |
|---|---|---|
| `compensation_id` | text | Row identifier. |
| `employee_id` | text | Refers to employee. |
| `effective_date` | date | When the salary took effect. |
| `entered_date` | date | When it was typed into the system. |
| `annual_salary` | integer | Yearly salary in whole currency units. |
| `currency` | text | Currency code. |
| `change_reason` | text | hire, promotion or annual_review. |

### termination

One row per ended employment. Key: `employee_id`.

| Column | Type | Description |
|---|---|---|
| `employee_id` | text | Refers to employee. |
| `termination_date` | date | Last day employed. |
| `termination_type` | text | voluntary or involuntary. |
| `reason_code` | text | Reason chosen by whoever processed the exit. |
