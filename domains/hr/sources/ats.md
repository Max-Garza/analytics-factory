# Applicant tracking system (ATS)

<!-- Generated: edit the generator, then run `uv run python -m data_generation docs`. -->

Owners are listed in the [domain registry](../../registry.yml).

## What it is

Candidates, requisitions and applications, with an activity log of every stage an application reached. `current_status` is the latest event. The data is one snapshot taken on 2026-11-30; recruiting history begins in late 2021.

## How records come to be

Candidates create profiles when they apply; recruiters open requisitions and log each stage. The system stops at the offer: it does not record whether someone who accepted ever started.

## Known limitations

- One person can have several candidate profiles.
- There is no employee identifier, so hires can only be matched to the HRIS on name, email and dates.
- Some requisitions use a retired org unit code.
- `location` is free text with several spellings per place.

## Tables

Files are in `data/landing/ats/` after running the generator.

### candidate

One row per candidate profile. Key: `candidate_id`.

| Column | Type | Description |
|---|---|---|
| `candidate_id` | text | Profile identifier. |
| `first_name` | text | First name. |
| `last_name` | text | Last name. |
| `email` | text | Address the profile was created with. |
| `created_at` | timestamp | When the profile was created. |

### requisition

A request to fill one position. Key: `requisition_id`.

| Column | Type | Description |
|---|---|---|
| `requisition_id` | text | Identifier. |
| `org_unit_code` | text | Hiring org unit, by master data code. |
| `job_code` | text | Job being hired, by HRIS job code. |
| `location` | text | Location as typed. |
| `opened_date` | date | When it opened. |
| `closed_date` | date | When an offer filled it; empty while open. |
| `status` | text | open or filled. |

### application

One candidate applying to one requisition. Key: `application_id`.

| Column | Type | Description |
|---|---|---|
| `application_id` | text | Identifier. |
| `candidate_id` | text | Refers to candidate. |
| `requisition_id` | text | Refers to requisition. |
| `source_channel` | text | Where the applicant came from. |
| `applied_at` | timestamp | When they applied. |
| `current_status` | text | Type of the latest event. |
| `offer_start_date` | date | Proposed first day, once an offer is made. |

### application_event

Activity log of application stages. Key: `event_id`.

| Column | Type | Description |
|---|---|---|
| `event_id` | text | Identifier. |
| `application_id` | text | Refers to application. |
| `event_type` | text | applied, screened, interview_scheduled, interviewed, offer_extended, offer_accepted, offer_declined, rejected or withdrawn. |
| `event_at` | timestamp | When it happened. |
