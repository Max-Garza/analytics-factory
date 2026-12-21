"""Seeded random draws that give the same results on every machine."""

import random
from collections.abc import Sequence


class Stream:
    """An independent sequence of draws for one subject.

    Each subject has its own stream, so adding a draw in one area does not shift the others.
    Everything is built on ``Random.random``, the one method Python keeps stable across
    versions.
    """

    def __init__(self, seed: int, name: str) -> None:
        """Seed from text, which does not depend on ``PYTHONHASHSEED``."""
        self._random = random.Random(f"{seed}:{name}")

    def fraction(self) -> float:
        """Return a number from 0 up to, but not including, 1."""
        return self._random.random()

    def chance(self, probability: float) -> bool:
        """Say yes with the given probability."""
        return self.fraction() < probability

    def between(self, low: int, high: int) -> int:
        """Return a whole number from low to high, both included."""
        return low + int(self.fraction() * (high - low + 1))

    def choice[T](self, items: Sequence[T]) -> T:
        """Return one item.

        Raises:
            ValueError: If there are no items.
        """
        if not items:
            raise ValueError("cannot choose from nothing")
        return items[int(self.fraction() * len(items))]

    def weighted[T](self, pairs: Sequence[tuple[T, int]]) -> T:
        """Return one value from (value, whole-number weight) pairs.

        Raises:
            ValueError: If there are no pairs.
        """
        if not pairs:
            raise ValueError("cannot choose from nothing")
        remaining = self.fraction() * sum(weight for _, weight in pairs)
        for value, weight in pairs:
            remaining -= weight
            if remaining < 0:
                return value
        return pairs[-1][0]

    def sample[T](self, items: Sequence[T], count: int) -> list[T]:
        """Return up to ``count`` different items, keeping their original order."""
        order = sorted(range(len(items)), key=lambda _: self.fraction())
        return [items[index] for index in sorted(order[: max(count, 0)])]
