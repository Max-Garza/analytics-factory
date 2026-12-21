"""Retired org units stay joinable and are marked."""

import duckdb


def test_retired_units_are_marked(warehouse: duckdb.DuckDBPyConnection) -> None:
    """Every unit the source calls retired is kept and flagged."""
    expected = warehouse.execute(
        "select count(distinct org_unit_hk) from raw_mdm.sat_org_unit where status = 'retired'"
    ).fetchone()[0]

    flagged = warehouse.execute(
        "select count(*) from main_marts.dim_org_unit where is_retired"
    ).fetchone()[0]

    assert flagged == expected > 0
