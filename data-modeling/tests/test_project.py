"""Rules every dbt model follows, whichever domain owns it."""

import re
from pathlib import Path

COMMENT = re.compile(r"--[^\n]*|\{#.*?#\}", re.S)
CLOCK = re.compile(r"\b(current_date|current_timestamp|now|today|get_current_time)\b", re.I)


def test_no_model_reads_the_clock() -> None:
    """The end of the data comes from the data, so a later build gives the same marts."""
    project = Path(__file__).parents[1]
    found = [
        str(path.relative_to(project))
        for folder in ("models", "macros")
        for path in (project / folder).rglob("*.sql")
        if CLOCK.search(COMMENT.sub("", path.read_text(encoding="utf-8")))
    ]

    assert found == []
