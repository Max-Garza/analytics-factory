"""Load every configured source into the warehouse.

Usage: ``uv run python -m ingestion``
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import duckdb
from analytics_core import find_repo_root

from ingestion.load import LoadError, read_sources, run_loads
from ingestion.plan import ConfigError, load_plan


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(prog="ingestion", description="Load source files.")
    parser.add_argument("--data-dir", type=Path, help="default: data/ in the repository")
    parser.add_argument("--warehouse", type=Path, help="default: warehouse.duckdb in --data-dir")
    parser.add_argument("--sources-dir", type=Path, help="default: the configured sources")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line, load the sources and report what was loaded."""
    args = build_parser().parse_args(argv)
    root = find_repo_root(Path(__file__))
    data_dir = args.data_dir or root / "data"
    warehouse = args.warehouse or data_dir / "warehouse.duckdb"
    try:
        sources = read_sources(args.sources_dir or root / "data-ingestion" / "sources")
        loads = load_plan(sources, data_dir)
        warehouse.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(warehouse)) as connection:
            counts = run_loads(loads, connection)
    except (ConfigError, LoadError, duckdb.Error) as error:
        print(f"Ingestion failed: {error}", file=sys.stderr)
        return 1
    for name, rows in counts.items():
        print(f"{name}: {rows:,} rows")
    print(f"Loaded {len(counts)} table(s) from {len(sources)} source(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
