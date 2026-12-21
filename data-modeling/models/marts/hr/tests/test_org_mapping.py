"""A filled org mapping must move later records to their successors and leave history alone.

The tracked mapping may be empty, so this builds its own, from where the reorganization moved
people, into a copy of the project and the warehouse.
"""

import shutil
from pathlib import Path

import duckdb
import pipeline
from analytics_core import find_repo_root

# Where the reorganization took most people of each team.
MOVES = """
    with assignments as (
        select
            org_unit_code,
            change_reason,
            lag(org_unit_code) over (
                partition by employee_id order by effective_date, assignment_id
            ) as previous_code
        from main_staging.stg_hris__job_assignment
    )
    select previous_code, mode(org_unit_code)
    from assignments
    where change_reason = 'reorganization' and org_unit_code != previous_code
    group by previous_code
    order by previous_code
"""


def build_with(mapping: list[tuple[str, str]], build_dir: Path, folder: Path) -> Path:
    """Rebuild everything downstream of the mapping in a copy and return its warehouse."""
    project = folder / "data-modeling"
    shutil.copytree(
        find_repo_root(Path(__file__)) / "data-modeling",
        project,
        ignore=shutil.ignore_patterns("target", "logs", "__pycache__"),
    )
    rows = "".join(f"{old},{new}\n" for old, new in mapping)
    seed = project / "seeds" / "master" / "org_unit_successor.csv"
    seed.write_bytes(f"retired_org_unit_code,successor_org_unit_code\n{rows}".encode())
    paths = pipeline.Paths(folder, folder)
    shutil.copy(build_dir / "warehouse.duckdb", paths.warehouse)

    dbt = pipeline.build_steps(paths)[-1]
    command = (*dbt.command, "--select", "org_unit_successor+")
    assert pipeline.run_step(pipeline.Step(dbt.name, command, dbt.env), folder) == 0
    return paths.warehouse


def test_filled_mapping_moves_only_later_records(build_dir: Path, tmp_path: Path) -> None:
    """Records from the retirement on move; earlier ones and the totals stay."""
    with duckdb.connect(str(build_dir / "warehouse.duckdb"), read_only=True) as connection:
        mapping = connection.execute(MOVES).fetchall()
    assert mapping

    warehouse = build_with(mapping, build_dir, tmp_path)

    with duckdb.connect(str(warehouse)) as db:
        db.execute(f"attach '{(build_dir / 'warehouse.duckdb').as_posix()}' as old (read_only)")
        one = lambda sql: db.execute(sql).fetchone()[0]  # noqa: E731
        codes = ", ".join(f"'{old}'" for old, _ in mapping)
        retired = "(select min(retired_date) from main_intermediate.int_org_unit_successor)"

        # There was something to move, and none of it is left behind.
        later = f"effective_date >= {retired} and recorded_org_unit_code in ({codes})"
        assert one(f"select count(*) from main_intermediate.int_assignment_history where {later}")
        for table, date in (
            ("fct_employee_month", "month_start"),
            ("fct_termination", "month_start"),
        ):
            moved = f"{date} >= {retired} and org_unit_code in ({codes})"
            assert one(f"select count(*) from main_marts.{table} where {moved}") == 0, table
        assert not one(
            f"""
            select count(*)
            from main_marts.fct_application
            inner join main_staging.stg_ats__requisition using (requisition_id)
            where
                opened_date >= {retired}
                and fct_application.org_unit_code in ({codes})
            """
        )
        # Months before the retirement are exactly as they were.
        for first, second in (("main_marts", "old.main_marts"), ("old.main_marts", "main_marts")):
            assert not one(
                f"""
                select count(*) from (
                    select * from {first}.fct_employee_month where month_start < {retired}
                    except all
                    select * from {second}.fct_employee_month where month_start < {retired}
                )
                """
            )
        headcount = "select count(*) from {}.fct_employee_month where is_active_at_month_end"
        assert one(headcount.format("main_marts")) == one(headcount.format("old.main_marts"))
