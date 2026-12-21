"""Write the headcount spreadsheet for a month.

Start Cube first with ``uv run python analytics-platform/scripts/pipeline.py serve``, and write
the month end's risk list, then run
``uv run python reverse-etl/spreadsheets/hr/headcount/headcount_report.py [--month YYYY-MM]``
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import pandas as pd
from analytics_data import cube
from analytics_data.published import published_dir
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from report_content import (
    GROUPS,
    QUERY,
    ReportError,
    by_group,
    check_listing,
    report_month,
    risk_counts,
    to_frame,
    trend,
)

FLAG_COMMAND = "uv run python predictive-modeling/rule-engines/hr/attrition/flag_run.py"
NOTES = [
    "Headcount is at month end; hires and exits are within the month. Figures come from Cube.",
    "Risk levels come from the attrition rule flag, which predicts weakly: read its results "
    "before acting on them.",
    "Risk counts use what had been entered by month end, so a group's size can differ from its "
    "headcount. Counts for small groups are withheld.",
]


def add_sheet(book: Workbook, title: str, table: pd.DataFrame) -> None:
    """Add a table as a sheet with a fixed, filterable heading row."""
    sheet = book.create_sheet(title)
    sheet.append(list(table.columns))
    for row in table.itertuples(index=False):
        sheet.append(list(row))
    for number, column in enumerate(table.columns, start=1):
        widest = max([len(str(column)), *(len(str(value)) for value in table[column])])
        sheet.column_dimensions[get_column_letter(number)].width = widest + 3
        sheet.cell(1, number).font = Font(bold=True)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def build(data: pd.DataFrame, listing: pd.DataFrame, month: pd.Period) -> Workbook:
    """Lay out the report."""
    book = Workbook()
    about = book.active
    about.title = "About"
    about.append([f"Headcount report, {month.strftime('%B %Y')}"])
    about["A1"].font = Font(bold=True, size=14)
    for note in NOTES:
        about.append([note])
        about.cell(about.max_row, 1).alignment = Alignment(wrap_text=True, vertical="top")
    about.column_dimensions["A"].width = 100
    for column, title in GROUPS.items():
        add_sheet(book, f"{title}s", by_group(data, column, month))
    add_sheet(book, "Trend", trend(data, month))
    add_sheet(book, "Risk", risk_counts(listing))
    return book


def read_listing(folder: Path, month: pd.Period) -> pd.DataFrame:
    """Read the risk list for the last day of a month.

    Raises:
        ReportError: If it has not been written.
    """
    day = month.end_time.date()
    path = folder / "predictions" / "attrition" / f"flags_{day}.csv"
    if not path.exists():
        raise ReportError(f"no risk list for {day}: run `{FLAG_COMMAND} --date {day}` first")
    return pd.read_csv(path)


def save(book: Workbook, target: Path) -> None:
    """Write the file whole or not at all.

    Raises:
        ReportError: If the file cannot be replaced, as when Excel has it open.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial")
    try:
        book.save(partial)
        partial.replace(target)
    except OSError as error:
        raise ReportError(f"could not write {target}; is it open? {error}") from error
    finally:
        partial.unlink(missing_ok=True)


def run(
    data_dir: Path, requested: pd.Period | None, load: Callable[[dict], list[dict]]
) -> tuple[pd.Period, Path]:
    """Write the report.

    Args:
        data_dir: The data folder, holding the risk list and receiving the report.
        requested: Month to report; the last of the data if none.
        load: Answers a Cube query.

    Returns:
        The month reported and the file written.

    Raises:
        CubeError: If Cube does not answer.
        ReportError: If the month or the risk list will not do. Nothing is written.
    """
    data = to_frame(load(QUERY))
    month = report_month(data, requested)
    listing = read_listing(data_dir, month)
    check_listing(listing, data, month)
    target = data_dir / "reports" / f"headcount_{month}.xlsx"
    save(build(data, listing, month), target)
    return month, target


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and write the report."""
    parser = argparse.ArgumentParser(description="Write the headcount spreadsheet.")
    parser.add_argument("--month", type=lambda text: pd.Period(text, freq="M"), help="YYYY-MM")
    args = parser.parse_args(argv)
    try:
        month, target = run(
            published_dir().parent, args.month, lambda query: cube.load(cube.server_url(), query)
        )
    except cube.CubeError as error:
        print(
            f"Report failed: {error}\nStart Cube with "
            "`uv run python analytics-platform/scripts/pipeline.py serve`.",
            file=sys.stderr,
        )
        return 1
    except ReportError as error:
        print(f"Report failed: {error}", file=sys.stderr)
        return 1
    print(f"Headcount report for {month}: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
