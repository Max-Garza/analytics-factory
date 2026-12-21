"""Score hire matching against the generator's answer key, which no model may read."""

from pathlib import Path

import duckdb


def test_matches_are_right_and_nearly_complete(
    warehouse: duckdb.DuckDBPyConnection, build_dir: Path
) -> None:
    """No match is wrong, and at least 98% of true hires are found."""
    key = (build_dir / "answer_key" / "hire.parquet").as_posix()

    wrong, found, true_hires = warehouse.execute(
        f"""
        select
            count(*) filter (
                where matched.employee_id is distinct from truth.employee_id
                and matched.employee_id is not null
            ),
            count(*) filter (where matched.employee_id = truth.employee_id),
            count(truth.employee_id)
        from main_intermediate.int_hire_match as matched
        full join read_parquet('{key}') as truth using (application_id)
        """
    ).fetchone()

    assert wrong == 0
    assert true_hires > 0
    assert found >= 0.98 * true_hires, (found, true_hires)
