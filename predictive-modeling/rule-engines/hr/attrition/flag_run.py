"""Flag attrition risk on a date and score the flag against what happened.

Usage: ``uv run python predictive-modeling/rule-engines/hr/attrition/flag_run.py
[--date YYYY-MM-DD]``
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pandas as pd
from analytics_data.published import MissingDataError, published_dir, read_published
from flag_rules import SCORE_DATES, can_score, flags, score

INPUTS = (
    "dim_employee",
    "fct_job_assignment",
    "fct_compensation",
    "dim_job",
    "dim_org_unit",
    "dim_location",
)


class DateOutOfRangeError(ValueError):
    """Raised when the data cannot say who was employed on a date."""


def output_dir(published: Path) -> Path:
    """Return where results go: beside the published data, which git ignores."""
    return published.parent / "predictions" / "attrition"


def run(published: Path, requested: date | None) -> tuple[Path, pd.DataFrame, list[date]]:
    """Write the flags for a date and the scores.

    Args:
        published: Folder of published marts.
        requested: Date to flag; the last date of the data if none.

    Returns:
        The file of flags, the scores, and the scoring dates the data does not yet cover.

    Raises:
        MissingDataError: If a mart has not been published.
        DateOutOfRangeError: If the date is outside the data. Nothing is written.
    """
    calendar = read_published("dim_date", published)["date_day"]
    first, last = calendar.min().date(), calendar.max().date()
    on = requested or last
    if not first <= on <= last:
        raise DateOutOfRangeError(f"{on} is outside the data, which runs {first} to {last}")
    marts = [read_published(name, published) for name in INPUTS]
    terminations = read_published("fct_termination", published)

    listing = flags(pd.Timestamp(on), *marts)
    scored = [
        score(flags(day, *marts), terminations, day)
        for day in SCORE_DATES
        if can_score(day, pd.Timestamp(last))
    ]
    unscored = [day.date() for day in SCORE_DATES if not can_score(day, pd.Timestamp(last))]
    scores = pd.concat(scored, ignore_index=True) if scored else pd.DataFrame()

    folder = output_dir(published)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"flags_{on.isoformat()}.csv"
    listing.to_csv(target, index=False, lineterminator="\n")
    scores.to_csv(folder / "scores.csv", index=False, lineterminator="\n")
    return target, scores, unscored


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and run the engine."""
    parser = argparse.ArgumentParser(description="Flag attrition risk and score the flag.")
    parser.add_argument("--date", type=date.fromisoformat, help="default: last date of the data")
    args = parser.parse_args(argv)
    try:
        target, scores, unscored = run(published_dir(), args.date)
    except (MissingDataError, DateOutOfRangeError) as error:
        print(f"Flagging failed: {error}", file=sys.stderr)
        return 1
    print(f"Flags written to {target}")
    if not scores.empty:
        print(scores.to_string(index=False))
    for day in unscored:
        print(f"{day} is not scored: the data ends before 12 months have passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
