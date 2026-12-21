"""List everyone employed on a date.

Usage: ``uv run python data-pulls/hr/headcount/headcount_pull.py [--date YYYY-MM-DD]``
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import duckdb
from analytics_data.published import MissingDataError, connect, published_dir
from headcount_rules import DateOutOfRangeError, output_file, pull_date

QUERY = Path(__file__).with_name("headcount.sql")


def roster(connection: duckdb.DuckDBPyConnection, as_of: date) -> duckdb.DuckDBPyConnection:
    """Run the pull's query over the published marts."""
    # A date's text form cannot carry anything else into the statement.
    connection.execute(f"set variable as_of = date '{as_of.isoformat()}'")
    return connection.execute(QUERY.read_text(encoding="utf-8"))


def run(published: Path, requested: date | None) -> tuple[date, Path, int]:
    """Write the roster for a date.

    Args:
        published: Folder of published marts.
        requested: Date asked for; the last date of the data if none.

    Returns:
        The date used, the file written and its number of rows.

    Raises:
        MissingDataError: If nothing has been published.
        DateOutOfRangeError: If the date is outside the data. Nothing is written.
    """
    with connect(published) as connection:
        first, last = connection.execute(
            "select min(date_day), max(date_day) from dim_date"
        ).fetchone()
        as_of = pull_date(requested, first, last)
        result = roster(connection, as_of)
        columns = [column[0] for column in result.description]
        rows = result.fetchdf()[columns]
    target = output_file(published, as_of)
    target.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(target, index=False, lineterminator="\n", date_format="%Y-%m-%d")
    return as_of, target, len(rows)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and run the pull."""
    parser = argparse.ArgumentParser(description="List everyone employed on a date.")
    parser.add_argument("--date", type=date.fromisoformat, help="default: last date of the data")
    args = parser.parse_args(argv)
    try:
        as_of, target, count = run(published_dir(), args.date)
    except (MissingDataError, DateOutOfRangeError) as error:
        print(f"Pull failed: {error}", file=sys.stderr)
        return 1
    print(f"{count} employed on {as_of}: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
