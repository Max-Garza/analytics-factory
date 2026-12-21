"""Simulate the applications behind every hire, working backwards from the start date."""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from data_generation import organization, settings
from data_generation.organization import DEPARTMENTS, Team
from data_generation.people import People, Person
from data_generation.randomness import Stream
from data_generation.workforce import Employment, Workforce, open_teams

_CHANNELS = (("job_board", 45), ("careers_site", 25), ("referral", 15), ("agency", 15))

Stages = list[tuple[str, date]]


@dataclass(eq=False)
class Candidate:
    """A candidate profile."""

    person: Person
    email: str
    duplicate: bool = False


@dataclass(eq=False)
class Requisition:
    """A position being filled."""

    team: Team
    job_code: str
    opened: date
    closed: date | None = None
    applicants: set[Candidate] = field(default_factory=set)


@dataclass(eq=False)
class Application:
    """One application and the dated stages it went through."""

    candidate: Candidate
    requisition: Requisition
    channel: str
    stages: list[tuple[str, datetime]]
    start_date: date | None = None
    accepted: bool = False
    employee_id: str | None = None


@dataclass
class Recruiting:
    """Everything that happened in recruiting."""

    candidates: list[Candidate] = field(default_factory=list)
    requisitions: list[Requisition] = field(default_factory=list)
    applications: list[Application] = field(default_factory=list)


def _days(count: int) -> timedelta:
    return timedelta(days=count)


class _Simulation:
    """Recruiting state shared between requisitions."""

    def __init__(self, seed: int, people: People) -> None:
        self.people = people
        self.result = Recruiting()
        self.profiles: dict[str, Candidate] = {}
        # Profiles that never led to a job, so they can apply again.
        self.reusable: list[Candidate] = []
        self.draw = Stream(seed, "recruiting")

    def profile(self, person: Person, email: str | None = None) -> Candidate:
        candidate = Candidate(person, email or person.email, duplicate=email is not None)
        self.result.candidates.append(candidate)
        self.profiles.setdefault(person.person_id, candidate)
        return candidate

    def applicant(self, requisition: Requisition) -> Candidate:
        """Return someone who is not going to start a job through this application."""
        if self.reusable and self.draw.chance(settings.REPEAT_APPLICANT):
            candidate = self.draw.choice(self.reusable)
            if candidate not in requisition.applicants:
                return candidate
        if self.reusable and self.draw.chance(settings.DUPLICATE_CANDIDATE):
            person = self.draw.choice(self.reusable).person
            candidate = self.profile(person, self.people.address(person.first, person.last))
        else:
            candidate = self.profile(self.people.new())
        self.reusable.append(candidate)
        return candidate

    def wait_days(self, team: Team) -> int:
        slow_team = next(d for d in DEPARTMENTS if d.code == team.department).slow_scheduling
        share = settings.SLOW_TEAM_SLOW_SHARE if slow_team else settings.FAST_TEAM_SLOW_SHARE
        if self.draw.chance(share):
            return self.draw.between(settings.SLOW_SCHEDULING_DAYS + 1, 35)
        return self.draw.between(3, settings.SLOW_SCHEDULING_DAYS)

    def apply(self, requisition: Requisition, candidate: Candidate, stages: Stages) -> Application:
        requisition.applicants.add(candidate)
        timed = [
            (name, datetime.combine(day, time(8)) + timedelta(seconds=self.draw.between(0, 36000)))
            for name, day in stages
            if day <= settings.AS_OF
        ]
        application = Application(candidate, requisition, self.draw.weighted(_CHANNELS), timed)
        self.result.applications.append(application)
        return application

    def offer_stages(self, team: Team, start: date) -> Stages:
        """Return the stages up to an offer whose proposed first day is ``start``."""
        offer = start - _days(self.draw.between(11, 36))
        interviewed = offer - _days(self.draw.between(2, 10))
        scheduled = interviewed - _days(self.draw.between(2, 8))
        screened = scheduled - _days(self.wait_days(team))
        return [
            ("applied", screened - _days(self.draw.between(3, 15))),
            ("screened", screened),
            ("interview_scheduled", scheduled),
            ("interviewed", interviewed),
            ("offer_extended", offer),
        ]

    def turned_down(self, team: Team, opened: date, latest: date) -> Stages:
        """Return the stages of an application that ends without an offer."""
        applied = opened + _days(self.draw.between(0, max((latest - opened).days, 0)))
        stages = [("applied", applied)]
        if not self.draw.chance(0.3):
            end = "rejected" if self.draw.chance(0.85) else "withdrawn"
            return [*stages, (end, applied + _days(self.draw.between(1, 20)))]
        screened = applied + _days(self.draw.between(3, 15))
        stages.append(("screened", screened))
        if not self.draw.chance(0.45):
            return [*stages, ("rejected", screened + _days(self.draw.between(1, 10)))]
        wait = self.wait_days(team)
        scheduled = screened + _days(wait)
        stages.append(("interview_scheduled", scheduled))
        slow = wait > settings.SLOW_SCHEDULING_DAYS
        withdraws = settings.WITHDRAWAL_AFTER_SLOW_SCHEDULING if slow else settings.WITHDRAWAL
        if self.draw.chance(withdraws):
            return [*stages, ("withdrawn", scheduled + _days(self.draw.between(1, 3)))]
        interviewed = scheduled + _days(self.draw.between(2, 8))
        return [
            *stages,
            ("interviewed", interviewed),
            ("rejected", interviewed + _days(self.draw.between(2, 12))),
        ]

    def offered_elsewhere(self, team: Team, start: date, outcome: str) -> tuple[Stages, date]:
        """Return an offer made before the eventual hire's, ending in ``outcome``."""
        proposed = start - _days(self.draw.between(7, 20))
        stages = self.offer_stages(team, proposed)
        answered = stages[-1][1] + _days(self.draw.between(1, 6))
        return [*stages, (outcome, answered)], proposed

    def fill(self, employment: Employment) -> None:
        team, start = employment.team, employment.hire_date
        winning = self.offer_stages(team, start)
        offered = winning[-1][1]
        accepted = offered + _days(self.draw.between(1, 6))
        declines = (
            settings.HIGH_OFFER_DECLINE
            if team.location == settings.HIGH_DECLINE_LOCATION
            else settings.OFFER_DECLINE
        )
        others: list[tuple[Stages, date]] = []
        while len(others) < 3 and self.draw.chance(declines):
            others.append(self.offered_elsewhere(team, start, "offer_declined"))
        if self.draw.chance(settings.NEVER_STARTED):
            others.append(self.offered_elsewhere(team, start, "offer_accepted"))

        earliest = min(stages[0][1] for stages in [winning, *(item for item, _ in others)])
        requisition = Requisition(
            team,
            organization.job_code(team.department, employment.level),
            earliest - _days(self.draw.between(1, 7)),
            closed=accepted,
        )
        self.result.requisitions.append(requisition)

        person = employment.person
        candidate = self.profiles.get(person.person_id) or self.profile(person)
        winner = self.apply(requisition, candidate, [*winning, ("offer_accepted", accepted)])
        winner.start_date, winner.accepted = start, True
        winner.employee_id = employment.employee_id
        for stages, proposed in others:
            application = self.apply(requisition, self.applicant(requisition), stages)
            application.start_date = proposed
            if stages[-1][0] == "offer_accepted":
                # They accepted and vanished, so they do not apply again.
                application.accepted = True
                if application.candidate in self.reusable:
                    self.reusable.remove(application.candidate)
        for _ in range(self.draw.between(*settings.OTHER_APPLICANTS)):
            stages = self.turned_down(team, requisition.opened, offered)
            self.apply(requisition, self.applicant(requisition), stages)

    def still_open(self) -> None:
        team = self.draw.choice(open_teams(settings.AS_OF))
        opened = settings.AS_OF - _days(self.draw.between(5, 55))
        level = self.draw.weighted([(1, 45), (2, 35), (3, 16), (4, 4)])
        requisition = Requisition(team, organization.job_code(team.department, level), opened)
        self.result.requisitions.append(requisition)
        for _ in range(self.draw.between(8, 30)):
            stages = self.turned_down(team, opened, settings.AS_OF)
            self.apply(requisition, self.applicant(requisition), stages)


def simulate_recruiting(
    seed: int, scale: float, people: People, workforce: Workforce
) -> Recruiting:
    """Build a requisition and its applications for every hire in the window.

    Args:
        seed: Seed for every draw.
        scale: Size relative to the full data set.
        people: Source of new identities.
        workforce: The true employment history.

    Returns:
        The true recruiting history, including requisitions still open.
    """
    simulation = _Simulation(seed, people)
    for employment in workforce.employments:
        if employment.hire_date >= settings.START:
            simulation.fill(employment)
    for _ in range(round(settings.OPEN_REQUISITIONS * scale)):
        simulation.still_open()
    return simulation.result
