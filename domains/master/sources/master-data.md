# Master data hub

<!-- Generated: edit the generator, then run `uv run python -m data_generation docs`. -->

Owners are listed in the [domain registry](../../registry.yml).

## What it is

The reference source for org units, locations and the company calendar, modeled as a data vault: hubs hold business keys, links hold relationships and satellites hold attributes over time. It holds no people.

## How records come to be

Data stewards maintain it. Org units are never deleted: the reorganization of 2024-04-01 retired some teams and created their successors, some under another department. The departments are Engineering, Product, Customer Operations, Field Services, Finance, People.

## Known limitations

- Nothing records which new team replaced which retired one.
- The calendar covers only 2022-01-01 to 2026-11-30.

## Tables

Files are in `data/landing/mdm/` after running the generator.

### hub_org_unit

One row for every org unit that has ever existed. Key: `org_unit_hk`.

| Column | Type | Description |
|---|---|---|
| `org_unit_hk` | text | Hash key. |
| `org_unit_code` | text | Business key used by other systems. |
| `load_date` | date | When the record was loaded. |
| `record_source` | text | System the record came from. |

### sat_org_unit

Org unit attributes over time. Key: `org_unit_hk`, `load_date`.

| Column | Type | Description |
|---|---|---|
| `org_unit_hk` | text | Refers to hub_org_unit. |
| `load_date` | date | When the record was loaded. |
| `name` | text | Org unit name. |
| `unit_type` | text | company, department or team. |
| `status` | text | active or retired. |

### link_org_unit_parent

Each child and parent pairing that has existed. Key: `org_parent_hk`.

| Column | Type | Description |
|---|---|---|
| `org_parent_hk` | text | Hash key. |
| `child_org_unit_hk` | text | Refers to hub_org_unit. |
| `parent_org_unit_hk` | text | Refers to hub_org_unit. |
| `load_date` | date | When the record was loaded. |
| `record_source` | text | System the record came from. |

### sat_org_unit_parent

When each pairing was in force. Key: `org_parent_hk`, `effective_from`.

| Column | Type | Description |
|---|---|---|
| `org_parent_hk` | text | Refers to link_org_unit_parent. |
| `effective_from` | date | First day in force. |
| `effective_to` | date | Last day in force; empty while current. |

### hub_location

One row for every location. Key: `location_hk`.

| Column | Type | Description |
|---|---|---|
| `location_hk` | text | Hash key. |
| `location_code` | text | Business key. |
| `load_date` | date | When the record was loaded. |
| `record_source` | text | System the record came from. |

### sat_location

Location attributes. Key: `location_hk`, `load_date`.

| Column | Type | Description |
|---|---|---|
| `location_hk` | text | Refers to hub_location. |
| `load_date` | date | When the record was loaded. |
| `name` | text | Canonical location name. |
| `is_remote` | boolean | Whether staff there work remotely. |

### calendar

One row per day. Key: `date`.

| Column | Type | Description |
|---|---|---|
| `date` | date | The day. |
| `year` | integer | Calendar year. |
| `quarter` | integer | Calendar quarter, 1 to 4. |
| `month` | integer | Month, 1 to 12. |
| `weekday` | text | Day of the week. |
| `is_weekend` | boolean | Saturday or Sunday. |
| `is_company_holiday` | boolean | Company-wide day off. |
