"""The same seed gives the same data, on any machine and in any process."""

import os
import subprocess
import sys

import pytest
from data_generation import settings
from data_generation.build import Data, build, digest

# Update only when a change to the data is intended. The failure message shows the new value.
FINGERPRINT = "5feae947ed49bf6bdc3abf27957f47a1e71197be9f9d04626a5173ca85facc60"

_PRINT_DIGEST = "from data_generation.build import build, digest; print(digest(build(scale={})))"


def test_separate_processes_agree(small_scale: float) -> None:
    """The result does not depend on how Python orders unordered collections."""
    results = {
        subprocess.run(
            [sys.executable, "-c", _PRINT_DIGEST.format(small_scale)],
            env={**os.environ, "PYTHONHASHSEED": hash_seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        for hash_seed in ("1", "2")
    }
    assert len(results) == 1


def test_fingerprint(small: Data) -> None:
    """A change to the generated data must be made on purpose."""
    assert digest(small) == FINGERPRINT


def test_another_seed_gives_other_records(small: Data, small_scale: float) -> None:
    """A different seed changes people and history but not the fixed master data."""
    other = build(seed=1, scale=small_scale)
    assert other["employee"] != small["employee"]
    assert other["application"] != small["application"]
    assert other["hub_org_unit"] == small["hub_org_unit"]


@pytest.mark.parametrize("scale", [0, -1, settings.MAX_SCALE + 1])
def test_unsupported_scale(scale: float) -> None:
    """A size outside the range is refused."""
    with pytest.raises(ValueError, match="scale"):
        build(scale=scale)


def test_smallest_scale_builds() -> None:
    """The smallest size still produces every table without failing."""
    assert build(scale=settings.MIN_SCALE)["employee"]
