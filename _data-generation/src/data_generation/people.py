"""Invented people and their email addresses."""

from dataclasses import dataclass

from data_generation import organization
from data_generation.randomness import Stream


@dataclass(frozen=True)
class Person:
    """One real identity, which may appear in several records."""

    person_id: str
    first: str
    last: str
    email: str


class People:
    """Hands out new people, and addresses that never repeat."""

    def __init__(self, seed: int) -> None:
        """Start with nobody."""
        self._stream = Stream(seed, "names")
        self._used: dict[str, int] = {}
        self._count = 0

    def new(self) -> Person:
        """Invent a person."""
        starts, ends, last_starts, last_ends = (
            self._stream.between(0, size - 1) for size in organization.NAME_SIZES
        )
        first = organization.first_name(starts, ends)
        last = organization.last_name(last_starts, last_ends)
        self._count += 1
        return Person(f"P{self._count:06}", first, last, self.address(first, last))

    def address(self, first: str, last: str, domain: str | None = None) -> str:
        """Return an unused address at a reserved example domain."""
        domain = domain or self._stream.choice(organization.PERSONAL_EMAIL_DOMAINS)
        name = f"{first}.{last}".lower()
        count = self._used.get(f"{name}@{domain}", 0) + 1
        self._used[f"{name}@{domain}"] = count
        return f"{name}{count if count > 1 else ''}@{domain}"
