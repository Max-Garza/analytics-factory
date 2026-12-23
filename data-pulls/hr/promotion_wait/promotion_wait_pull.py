"""List everyone employed at the end of the data who has waited three years for a promotion.

Usage: ``uv run python data-pulls/hr/promotion_wait/promotion_wait_pull.py``
"""

import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import duckdb
from analytics_data.published import MissingDataError, connect, published_dir
from promotion_wait_rules import cutoff, output_file

QUERY = Path(__file__).with_name("promotion_wait.sql")


def waiting(connection: duckdb.DuckDBPyConnection, as_of: date) -> duckdb.DuckDBPyConnection:
    """Run the pull's query over the published marts, for the people employed on a date."""
    # A date's text form cannot carry anything else into the statement.
    connection.execute(f"set variable as_of = date '{as_of.isoformat()}'")
    connection.execute(f"set variable cutoff = date '{cutoff(as_of).isoformat()}'")
    return connection.execute(QUERY.read_text(encoding="utf-8"))


def run(published: Path) -> tuple[date, Path, int]:
    """Write the list as of the last day of the data, never today.

    Args:
        published: Folder of published marts.

    Returns:
        The date used, the file written and its number of rows.

    Raises:
        MissingDataError: If nothing has been published.
    """
    with connect(published) as connection:
        as_of = connection.execute("select max(date_day) from dim_date").fetchone()[0]
        result = waiting(connection, as_of)
        columns = [column[0] for column in result.description]
        rows = result.fetchdf()[columns]
    target = output_file(published, as_of)
    target.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(target, index=False, lineterminator="\n", date_format="%Y-%m-%d")
    return as_of, target, len(rows)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the pull and say where it went. It takes no arguments."""
    if argv is None:
        argv = sys.argv[1:]
    if argv:
        print("Pull failed: it takes no arguments", file=sys.stderr)
        return 2
    try:
        as_of, target, count = run(published_dir())
    except MissingDataError as error:
        print(f"Pull failed: {error}", file=sys.stderr)
        return 1
    print(f"{count} waiting since {cutoff(as_of)} or earlier, as of {as_of}: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
