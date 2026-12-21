"""Generate the source data, or its documentation.

Usage: ``uv run python -m data_generation generate`` or ``... docs``
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from analytics_core import find_repo_root

from data_generation import documentation, settings
from data_generation.build import build
from data_generation.writer import write


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(prog="data_generation", description="Fictional source data.")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="write the source tables as Parquet")
    generate.add_argument("--seed", type=int, default=settings.DEFAULT_SEED)
    generate.add_argument(
        "--scale",
        type=float,
        default=1.0,
        help=f"size relative to the full set ({settings.MIN_SCALE} to {settings.MAX_SCALE:g})",
    )
    generate.add_argument("--data-dir", type=Path, help="default: data/ in the repository")
    commands.add_parser("docs", help="update the source documents in the domain folders")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and run it."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "docs":
        written = documentation.write_documents(find_repo_root(Path(__file__)))
        for path in written:
            print(f"Wrote {path}")
        if not written:
            print("Documents are up to date.")
        return 0

    try:
        data = build(args.seed, args.scale)
    except ValueError as error:
        parser.error(str(error))
    data_dir = args.data_dir or find_repo_root(Path(__file__)) / "data"
    write(data, data_dir)
    for name, rows in data.items():
        print(f"{name}: {len(rows):,} rows")
    print(f"Written to {data_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
