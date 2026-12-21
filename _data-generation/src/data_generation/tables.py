"""The source tables: the one definition of their columns, used for data and documentation."""

from collections.abc import Mapping
from dataclasses import dataclass

SOURCES = ("mdm", "hris", "ats")
ANSWER_KEY = "answer_key"


@dataclass(frozen=True)
class Column:
    """One column. ``kind`` is text, integer, boolean, date or timestamp."""

    name: str
    kind: str
    description: str


@dataclass(frozen=True)
class Table:
    """One source table; rows are sorted by ``key`` before writing."""

    source: str
    name: str
    description: str
    columns: tuple[Column, ...]
    key: tuple[str, ...]


def _table(source: str, name: str, description: str, key: str, *columns: str) -> Table:
    """Build a table from ``name:kind:description`` column texts."""
    parsed = tuple(Column(*column.split(":", 2)) for column in columns)
    return Table(source, name, description, parsed, tuple(key.split()))


_LOADED = "load_date:date:When the record was loaded."
_SOURCE = "record_source:text:System the record came from."

TABLES: tuple[Table, ...] = (
    _table(
        "mdm",
        "hub_org_unit",
        "One row for every org unit that has ever existed.",
        "org_unit_hk",
        "org_unit_hk:text:Hash key.",
        "org_unit_code:text:Business key used by other systems.",
        _LOADED,
        _SOURCE,
    ),
    _table(
        "mdm",
        "sat_org_unit",
        "Org unit attributes over time.",
        "org_unit_hk load_date",
        "org_unit_hk:text:Refers to hub_org_unit.",
        _LOADED,
        "name:text:Org unit name.",
        "unit_type:text:company, department or team.",
        "status:text:active or retired.",
    ),
    _table(
        "mdm",
        "link_org_unit_parent",
        "Each child and parent pairing that has existed.",
        "org_parent_hk",
        "org_parent_hk:text:Hash key.",
        "child_org_unit_hk:text:Refers to hub_org_unit.",
        "parent_org_unit_hk:text:Refers to hub_org_unit.",
        _LOADED,
        _SOURCE,
    ),
    _table(
        "mdm",
        "sat_org_unit_parent",
        "When each pairing was in force.",
        "org_parent_hk effective_from",
        "org_parent_hk:text:Refers to link_org_unit_parent.",
        "effective_from:date:First day in force.",
        "effective_to:date:Last day in force; empty while current.",
    ),
    _table(
        "mdm",
        "hub_location",
        "One row for every location.",
        "location_hk",
        "location_hk:text:Hash key.",
        "location_code:text:Business key.",
        _LOADED,
        _SOURCE,
    ),
    _table(
        "mdm",
        "sat_location",
        "Location attributes.",
        "location_hk load_date",
        "location_hk:text:Refers to hub_location.",
        _LOADED,
        "name:text:Canonical location name.",
        "is_remote:boolean:Whether staff there work remotely.",
    ),
    _table(
        "mdm",
        "calendar",
        "One row per day.",
        "date",
        "date:date:The day.",
        "year:integer:Calendar year.",
        "quarter:integer:Calendar quarter, 1 to 4.",
        "month:integer:Month, 1 to 12.",
        "weekday:text:Day of the week.",
        "is_weekend:boolean:Saturday or Sunday.",
        "is_company_holiday:boolean:Company-wide day off.",
    ),
    _table(
        "hris",
        "employee",
        "One row per employment record.",
        "employee_id",
        "employee_id:text:Identifier of the employment record.",
        "first_name:text:First name.",
        "last_name:text:Last name.",
        "personal_email:text:Home email, if given.",
        "work_email:text:Company email.",
        "hire_date:date:First day of this employment.",
        "employment_status:text:active or terminated.",
    ),
    _table(
        "hris",
        "job_profile",
        "Jobs and their pay bands.",
        "job_code",
        "job_code:text:Job identifier.",
        "job_title:text:Title.",
        "job_family:text:Group of related jobs.",
        "job_level:integer:1 (entry) to 4 (lead).",
        "pay_band_min:integer:Lowest annual salary of the band.",
        "pay_band_max:integer:Highest annual salary of the band.",
    ),
    _table(
        "hris",
        "job_assignment",
        "Effective-dated job history.",
        "assignment_id",
        "assignment_id:text:Row identifier; for one employee, later changes have higher ids.",
        "employee_id:text:Refers to employee.",
        "effective_date:date:When the change took effect.",
        "entered_date:date:When it was typed into the system.",
        "org_unit_code:text:Org unit, by master data code.",
        "job_code:text:Refers to job_profile.",
        "manager_employee_id:text:Manager's employee_id; empty for managers.",
        "work_location:text:Location as typed.",
        "change_reason:text:hire, promotion, manager_change or reorganization.",
    ),
    _table(
        "hris",
        "compensation",
        "Effective-dated salary history.",
        "compensation_id",
        "compensation_id:text:Row identifier.",
        "employee_id:text:Refers to employee.",
        "effective_date:date:When the salary took effect.",
        "entered_date:date:When it was typed into the system.",
        "annual_salary:integer:Yearly salary in whole currency units.",
        "currency:text:Currency code.",
        "change_reason:text:hire, promotion or annual_review.",
    ),
    _table(
        "hris",
        "termination",
        "One row per ended employment.",
        "employee_id",
        "employee_id:text:Refers to employee.",
        "termination_date:date:Last day employed.",
        "termination_type:text:voluntary or involuntary.",
        "reason_code:text:Reason chosen by whoever processed the exit.",
    ),
    _table(
        "ats",
        "candidate",
        "One row per candidate profile.",
        "candidate_id",
        "candidate_id:text:Profile identifier.",
        "first_name:text:First name.",
        "last_name:text:Last name.",
        "email:text:Address the profile was created with.",
        "created_at:timestamp:When the profile was created.",
    ),
    _table(
        "ats",
        "requisition",
        "A request to fill one position.",
        "requisition_id",
        "requisition_id:text:Identifier.",
        "org_unit_code:text:Hiring org unit, by master data code.",
        "job_code:text:Job being hired, by HRIS job code.",
        "location:text:Location as typed.",
        "opened_date:date:When it opened.",
        "closed_date:date:When an offer filled it; empty while open.",
        "status:text:open or filled.",
    ),
    _table(
        "ats",
        "application",
        "One candidate applying to one requisition.",
        "application_id",
        "application_id:text:Identifier.",
        "candidate_id:text:Refers to candidate.",
        "requisition_id:text:Refers to requisition.",
        "source_channel:text:Where the applicant came from.",
        "applied_at:timestamp:When they applied.",
        "current_status:text:Type of the latest event.",
        "offer_start_date:date:Proposed first day, once an offer is made.",
    ),
    _table(
        "ats",
        "application_event",
        "Activity log of application stages.",
        "event_id",
        "event_id:text:Identifier.",
        "application_id:text:Refers to application.",
        "event_type:text:applied, screened, interview_scheduled, interviewed, "
        "offer_extended, offer_accepted, offer_declined, rejected or withdrawn.",
        "event_at:timestamp:When it happened.",
    ),
    _table(
        ANSWER_KEY,
        "person_record",
        "Which records belong to the same real person.",
        "system record_id",
        "person_id:text:True identity.",
        "system:text:hris or ats.",
        "record_id:text:employee_id or candidate_id.",
    ),
    _table(
        ANSWER_KEY,
        "hire",
        "The employment record behind each accepted offer.",
        "application_id",
        "application_id:text:Accepted application.",
        "employee_id:text:Employment record; empty if they never started.",
    ),
    _table(
        ANSWER_KEY,
        "problem",
        "Each record with an injected problem.",
        "problem source table_name record_id",
        "problem:text:Which problem.",
        "source:text:Source system.",
        "table_name:text:Table.",
        "record_id:text:Key of the affected row.",
    ),
)

BY_NAME: Mapping[str, Table] = {table.name: table for table in TABLES}
