"""Simulate who worked where, month by month, and why they left.

This is the true history. The source tables, with their problems, are derived from it.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from data_generation import organization, settings
from data_generation.dates import add_months, whole_months
from data_generation.organization import DEPARTMENTS, TEAMS, Team
from data_generation.people import People, Person
from data_generation.randomness import Stream

_VOLUNTARY_REASONS = ("BETTER_PAY", "CAREER_GROWTH", "MANAGER", "RELOCATION", "FAMILY")
_INVOLUNTARY_REASONS = ("PERFORMANCE", "REDUNDANCY")


@dataclass
class Employment:
    """One employment record and its current state."""

    employee_id: str
    person: Person
    work_email: str
    hire_date: date
    team: Team
    level: int
    salary: int
    promoted_on: date
    rehire: bool = False
    manager_id: str | None = None
    manager_changed_on: date | None = None
    termination_date: date | None = None


@dataclass
class Workforce:
    """Everything that happened to employees."""

    employments: list[Employment] = field(default_factory=list)
    assignments: list[dict] = field(default_factory=list)
    compensations: list[dict] = field(default_factory=list)
    terminations: list[dict] = field(default_factory=list)


def is_low_pay(department: str, level: int, salary: int) -> bool:
    """Say whether a salary sits low in its band."""
    low, high = organization.pay_band(department, level)
    return salary < low + (high - low) * settings.LOW_PAY_POSITION


def exit_chance(employment: Employment, month: date) -> float:
    """Return the chance of a voluntary exit during the month starting on ``month``."""
    chance = settings.VOLUNTARY_EXIT
    early_from, early_to = settings.EARLY_TENURE_MONTHS
    if early_from <= whole_months(employment.hire_date, month) <= early_to:
        chance *= settings.EARLY_TENURE_EFFECT
    if is_low_pay(employment.team.department, employment.level, employment.salary):
        chance *= settings.LOW_PAY_EFFECT
    if whole_months(employment.promoted_on, month) >= settings.OVERDUE_PROMOTION_MONTHS:
        chance *= settings.OVERDUE_PROMOTION_EFFECT
    changed = employment.manager_changed_on
    if changed and changed >= add_months(month, -settings.MANAGER_CHANGE_MONTHS):
        chance *= settings.MANAGER_CHANGE_EFFECT
    return chance


def open_teams(day: date, department: str | None = None) -> list[Team]:
    """Return the teams that exist on a day, optionally those of one department."""
    reorganized = day >= settings.REORGANIZATION
    retired = {team.replaces for team in TEAMS if team.replaces}
    return [
        team
        for team in TEAMS
        if (department is None or team.department == department)
        and (team.code not in retired if reorganized else team.replaces is None)
    ]


class _Simulation:
    """Month-by-month state of the company."""

    def __init__(self, seed: int, people: People) -> None:
        self.people = people
        self.result = Workforce()
        self.active: list[Employment] = []
        self.managers: dict[str, str] = {}
        self.former: list[Employment] = []
        self.exits = Stream(seed, "exits")
        self.pay = Stream(seed, "pay")
        self.moves = Stream(seed, "moves")
        self.hiring = Stream(seed, "hiring")

    def assign(self, employment: Employment, day: date, reason: str) -> None:
        if reason == "hire":
            entered = day - timedelta(days=self.moves.between(0, 10))
        else:
            entered = day + timedelta(days=self.moves.between(0, 5))
        self.result.assignments.append(
            {
                "assignment_id": f"A{len(self.result.assignments) + 1:07}",
                "employee_id": employment.employee_id,
                "effective_date": day,
                "entered_date": min(entered, settings.AS_OF),
                "org_unit_code": employment.team.code,
                "job_code": organization.job_code(employment.team.department, employment.level),
                "manager_employee_id": employment.manager_id,
                "work_location": employment.team.location,
                "change_reason": reason,
            }
        )

    def paid(self, employment: Employment, day: date, reason: str) -> None:
        self.result.compensations.append(
            {
                "compensation_id": f"C{len(self.result.compensations) + 1:07}",
                "employee_id": employment.employee_id,
                "effective_date": day,
                "entered_date": min(day, settings.AS_OF),
                "annual_salary": employment.salary,
                "currency": "USD",
                "change_reason": reason,
            }
        )

    def salary_for(self, department: str, level: int) -> int:
        low, high = organization.pay_band(department, level)
        low_paid = self.pay.chance(settings.LOW_PAY_SHARE)
        position = self.pay.between(0, 24) if low_paid else self.pay.between(25, 85)
        return low + (high - low) * position // 100

    def pick_team(self, day: date) -> Team:
        department = self.hiring.weighted([(item.code, item.weight) for item in DEPARTMENTS])
        return self.hiring.choice(open_teams(day, department))

    def employ(self, person: Person, day: date, team: Team, level: int) -> Employment:
        employment = Employment(
            employee_id=f"E{len(self.result.employments) + 1:05}",
            person=person,
            work_email=self.people.address(
                person.first, person.last, organization.WORK_EMAIL_DOMAIN
            ),
            hire_date=day,
            team=team,
            level=level,
            salary=self.salary_for(team.department, level),
            promoted_on=day,
        )
        self.result.employments.append(employment)
        self.active.append(employment)
        return employment

    def open_workforce(self, headcount: int) -> None:
        """Create the people already employed when the window starts."""
        tenures = []
        for _ in range(headcount):
            low, high = self.hiring.weighted(
                [((30, 365), 30), ((366, 1095), 35), ((1096, 1825), 20), ((1826, 3300), 15)]
            )
            tenures.append(self.hiring.between(low, high))
        for tenure in sorted(tenures, reverse=True):
            day = settings.START - timedelta(days=tenure)
            team = self.pick_team(day)
            level = self.hiring.weighted([(1, 30), (2, 40), (3, 22), (4, 8)])
            promoted = level > 1 and tenure > 760 and self.hiring.chance(0.6)
            employment = self.employ(self.people.new(), day, team, level - promoted)
            manager = self.managers.setdefault(team.code, employment.employee_id)
            employment.manager_id = None if manager == employment.employee_id else manager
            self.assign(employment, day, "hire")
            self.paid(employment, day, "hire")
            if promoted:
                earliest = add_months(day, 13)
                span = whole_months(earliest, add_months(settings.START, -1))
                when = add_months(earliest, self.hiring.between(0, max(span, 0)))
                employment.level = level
                employment.salary = self.salary_for(team.department, level)
                employment.promoted_on = when
                self.assign(employment, when, "promotion")
                self.paid(employment, when, "promotion")

    def reorganize(self, day: date) -> None:
        successors = {team.replaces: team for team in TEAMS if team.replaces}
        for old, new in successors.items():
            if old in self.managers:
                self.managers[new.code] = self.managers.pop(old)
        for employment in self.active:
            if successor := successors.get(employment.team.code):
                employment.team = successor
                self.assign(employment, day, "reorganization")

    def raise_salaries(self, day: date) -> None:
        for employment in self.active:
            if employment.hire_date >= date(day.year, 1, 1):
                continue
            _, high = organization.pay_band(employment.team.department, employment.level)
            raised = employment.salary * (100 + settings.MERIT_RAISE_PERCENT) // 100
            if (salary := min(raised, high)) > employment.salary:
                employment.salary = salary
                self.paid(employment, day, "annual_review")

    def change_managers(self, day: date) -> None:
        members: dict[str, list[Employment]] = {}
        for employment in self.active:
            members.setdefault(employment.team.code, []).append(employment)
        for code in sorted(members):
            current = self.managers.get(code)
            staying = any(member.employee_id == current for member in members[code])
            if staying and not self.moves.chance(settings.MANAGER_ROTATION):
                continue
            others = [member for member in members[code] if member.employee_id != current]
            if not others:
                continue
            chosen = min(others, key=lambda item: (-item.level, item.hire_date, item.employee_id))
            self.managers[code] = chosen.employee_id
            for member in members[code]:
                manager = None if member is chosen else chosen.employee_id
                if member.manager_id != manager:
                    member.manager_id = manager
                    member.manager_changed_on = day
                    self.assign(member, day, "manager_change")

    def promote(self, day: date) -> None:
        for employment in self.active:
            waited = whole_months(employment.promoted_on, day)
            if employment.level < 4 and waited >= 12 and self.moves.chance(settings.PROMOTION):
                employment.level += 1
                low, high = organization.pay_band(employment.team.department, employment.level)
                floor = low + (high - low) * settings.PROMOTION_FLOOR_PERCENT // 100
                employment.salary = max(employment.salary * 108 // 100, floor)
                employment.promoted_on = day
                self.assign(employment, day, "promotion")
                self.paid(employment, day, "promotion")

    def leave(self, day: date) -> None:
        last_offset = (add_months(day, 1) - day).days - 1
        staying = []
        for employment in self.active:
            chance = exit_chance(employment, day)
            draw = self.exits.fraction()
            if draw >= chance + settings.INVOLUNTARY_EXIT:
                staying.append(employment)
                continue
            voluntary = draw < chance
            left = min(day + timedelta(days=self.exits.between(1, last_offset)), settings.AS_OF)
            employment.termination_date = left
            if voluntary:
                self.former.append(employment)
            self.result.terminations.append(
                {
                    "employee_id": employment.employee_id,
                    "termination_date": left,
                    "termination_type": "voluntary" if voluntary else "involuntary",
                    "reason_code": self.exits.choice(
                        _VOLUNTARY_REASONS if voluntary else _INVOLUNTARY_REASONS
                    ),
                }
            )
        self.active = staying

    def hire(self, day: date, wanted: int) -> None:
        last_offset = (add_months(day, 1) - day).days - 1
        offsets = sorted(self.hiring.between(1, last_offset) for _ in range(wanted))
        for offset in offsets:
            start = day + timedelta(days=offset)
            eligible = [old for old in self.former if old.termination_date < add_months(day, -6)]
            team = self.pick_team(start)
            if eligible and self.hiring.chance(settings.REHIRE):
                old = self.hiring.choice(eligible)
                self.former.remove(old)
                employment = self.employ(old.person, start, team, old.level)
                employment.rehire = True
            else:
                level = self.hiring.weighted([(1, 45), (2, 35), (3, 16), (4, 4)])
                employment = self.employ(self.people.new(), start, team, level)
            manager = self.managers.get(team.code)
            employment.manager_id = manager
            self.assign(employment, start, "hire")
            self.paid(employment, start, "hire")


def simulate_workforce(seed: int, scale: float, people: People) -> Workforce:
    """Run the company from the start date to the as-of date.

    Changes take effect on the first of a month and exits happen later in it, so the state
    recorded on the first is the state that drove that month's exits.

    Args:
        seed: Seed for every draw.
        scale: Size relative to the full data set.
        people: Source of new identities.

    Returns:
        The true employment history.
    """
    simulation = _Simulation(seed, people)
    simulation.open_workforce(round(settings.OPENING_HEADCOUNT * scale))
    months = whole_months(settings.START, settings.AS_OF) + 1
    growth = settings.CLOSING_HEADCOUNT - settings.OPENING_HEADCOUNT
    for index in range(months):
        day = add_months(settings.START, index)
        if day == settings.REORGANIZATION:
            simulation.reorganize(day)
        if day.month == 4:
            simulation.raise_salaries(day)
        simulation.change_managers(day)
        simulation.promote(day)
        simulation.leave(day)
        target = (settings.OPENING_HEADCOUNT + growth * (index + 1) / months) * scale
        simulation.hire(day, max(round(target) - len(simulation.active), 0))
    return simulation.result
