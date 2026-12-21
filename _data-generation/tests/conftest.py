"""Data sets shared by the tests. Full-size sets are built once, as they take seconds each."""

import pytest
from data_generation.build import Data, build

SMALL = 0.05
SEEDS = (42, 7)


@pytest.fixture(scope="session")
def small_scale() -> float:
    """The size used where the amount of data does not matter."""
    return SMALL


@pytest.fixture(scope="session")
def small() -> Data:
    """A small data set with the default seed."""
    return build(scale=SMALL)


@pytest.fixture(scope="session", params=SEEDS, ids=lambda seed: f"seed{seed}")
def full(request: pytest.FixtureRequest) -> Data:
    """A full-size data set, for each of two seeds."""
    return build(seed=request.param)
