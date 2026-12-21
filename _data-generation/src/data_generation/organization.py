"""The fictional company: its locations, org units, jobs and invented names."""

from dataclasses import dataclass

COMPANY = ("TAV", "Tavrin Holdings")
WORK_EMAIL_DOMAIN = "tavrin.example.com"
PERSONAL_EMAIL_DOMAINS = ("example.com", "example.org", "example.net")

# Code, canonical name, then the ways people type it.
LOCATIONS = (
    ("LOC-VEL", "Veltmoor", ("veltmoor", "Veltmoor HQ", "Veltmor")),
    ("LOC-QUI", "Quillbrook", ("quillbrook", "Quill Brook", "QUILLBROOK")),
    ("LOC-OST", "Osterfell", ("osterfell", "Oster Fell", "Osterfel")),
    ("LOC-BRA", "Brackmere", ("brackmere", "Brackmere Office", "BRACKMERE")),
    ("LOC-REM", "Remote", ("remote", "WFH", "Home based")),
)
REMOTE = "LOC-REM"


@dataclass(frozen=True)
class Department:
    """A department, its job family and how it hires."""

    code: str
    name: str
    job_title: str
    pay_percent: int
    weight: int
    slow_scheduling: bool = False


DEPARTMENTS = (
    Department("ENG", "Engineering", "Engineer", 128, 28, True),
    Department("PRD", "Product", "Product Specialist", 118, 12),
    Department("CUS", "Customer Operations", "Customer Advocate", 84, 26),
    Department("FLD", "Field Services", "Field Technician", 92, 20, True),
    Department("FIN", "Finance", "Finance Analyst", 108, 8),
    Department("PPL", "People", "People Partner", 98, 6),
)

LEVEL_TITLES = ("Associate {}", "{}", "Senior {}", "Lead {}")
LEVEL_BANDS = ((45_000, 65_000), (60_000, 85_000), (80_000, 115_000), (105_000, 150_000))


@dataclass(frozen=True)
class Team:
    """A team. One that replaces another exists from the reorganization on."""

    code: str
    name: str
    department: str
    location: str
    replaces: str | None = None


def _teams() -> tuple[Team, ...]:
    """Build the teams of every department, before and after the reorganization."""
    sizes = {"ENG": 10, "PRD": 4, "CUS": 9, "FLD": 8, "FIN": 3, "PPL": 2}
    codes = [code for code, _, _ in LOCATIONS]
    teams = []
    for department in DEPARTMENTS:
        for number in range(1, sizes[department.code] + 1):
            location = codes[len(teams) % len(codes)]
            code = f"{department.code}-{number:02}"
            teams.append(Team(code, f"{department.name} {number}", department.code, location))
    by_code = {team.code: team for team in teams}
    successors = (
        ("ENG-11", "Platform Engineering", "ENG", "ENG-02"),
        ("ENG-12", "Data Engineering", "ENG", "ENG-03"),
        ("ENG-13", "Product Engineering", "ENG", "PRD-02"),
        ("CUS-11", "Customer Care North", "CUS", "CUS-01"),
        ("CUS-12", "Customer Care South", "CUS", "CUS-02"),
        ("CUS-13", "Remote Support", "CUS", "FLD-01"),
    )
    for code, name, department, old in successors:
        teams.append(Team(code, name, department, by_code[old].location, replaces=old))
    return tuple(teams)


TEAMS = _teams()


def job_code(department: str, level: int) -> str:
    """Return the job code of one level in a department."""
    return f"{department}-L{level}"


def pay_band(department: str, level: int) -> tuple[int, int]:
    """Return the lowest and highest annual salary of a job."""
    percent = next(item.pay_percent for item in DEPARTMENTS if item.code == department)
    low, high = LEVEL_BANDS[level - 1]
    return low * percent // 100, high * percent // 100


def _words(text: str) -> tuple[str, ...]:
    """Split a space-separated list of name parts."""
    return tuple(text.split())


_FIRST_STARTS = _words(
    "Ab Bri Cal Dor El Fen Gwy Hal Iv Jor Kel Lur Mav Nim Or Pel Quo Ras Sel Tav"
)
_FIRST_ENDS = _words("a an ara ek el en eth ia il in is o on or ra ric ta us wen yn")
_LAST_STARTS = _words(
    "Alder Brin Corv Dunn Esk Farrow Glim Hask Ivar Jessam Kestr Lorn Marr Nettle Orr Pask "
    "Quell Rook Sallow Thorn Umber Vant Wend Yarrow Zell Amber Birk Cinder Drift Ember"
)
_LAST_ENDS = _words(
    "by combe croft dale den feld ford gate holm hurst ley lock mark mere moor more shaw "
    "stead stow thorpe vale vane wick well win wood worth wyn yate ton"
)

NAME_SIZES = (len(_FIRST_STARTS), len(_FIRST_ENDS), len(_LAST_STARTS), len(_LAST_ENDS))


def first_name(start: int, end: int) -> str:
    """Return an invented first name."""
    return _FIRST_STARTS[start] + _FIRST_ENDS[end]


def last_name(start: int, end: int) -> str:
    """Return an invented last name."""
    return _LAST_STARTS[start] + _LAST_ENDS[end]
