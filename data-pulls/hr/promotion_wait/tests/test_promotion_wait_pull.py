"""The pull's cutoff rule, and its query over a few made-up records."""

import csv
from datetime import date
from pathlib import Path

import duckdb
import pytest
from promotion_wait_pull import main, run
from promotion_wait_rules import cutoff

LAST = date(2026, 11, 30)


def test_cutoff_is_the_same_day_three_years_before() -> None:
    """Whole calendar years."""
    assert cutoff(LAST) == date(2023, 11, 30)
    assert cutoff(date(2026, 1, 1), years=1) == date(2025, 1, 1)


def test_cutoff_from_29_february_is_28_february() -> None:
    """The same day does not exist three years before."""
    assert cutoff(date(2028, 2, 29)) == date(2025, 2, 28)


@pytest.fixture
def published(tmp_path: Path) -> Path:
    """Records that sit on each side of every rule.

    E1 promoted exactly three years before the last day; E2 a day later. E3 never promoted, hired
    long ago; E4 the same but left before the last day; E5 the same, whose last day is the last day
    of the data. E6 promoted long ago, in a team of another department.
    """
    folder = tmp_path / "published"
    folder.mkdir()
    marts = {
        "dim_date": "select unnest([date '2020-01-01', date '2026-11-30']) as date_day",
        "dim_employee": """select * from (values
            ('E1', date '2020-01-01', null::date, 'A', 'J1', 'M'),
            ('E2', date '2020-01-01', null::date, 'A', 'J1', 'M'),
            ('E3', date '2021-05-01', null::date, 'A', 'J2', null),
            ('E4', date '2021-05-01', date '2026-11-29', 'A', 'J2', 'M'),
            ('E5', date '2021-05-01', date '2026-11-30', 'A', 'J2', 'M'),
            ('E6', date '2020-01-01', null::date, 'B', 'J2', 'E3')
        ) as t (employee_id, hire_date, termination_date, org_unit_code, job_code,
                manager_employee_id)""",
        "fct_promotion_wait": """select * from (values
            ('E1', date '2023-11-30', date '2023-11-30'),
            ('E2', date '2023-12-01', date '2023-12-01'),
            ('E3', null::date, date '2021-05-01'),
            ('E4', null::date, date '2021-05-01'),
            ('E5', null::date, date '2021-05-01'),
            ('E6', date '2021-03-01', date '2021-03-01')
        ) as t (employee_id, last_promotion_date, wait_start_date)""",
        "dim_job": """select * from (values ('J1', 'Analyst'), ('J2', 'Lead'))
            as t (job_code, job_title)""",
        "dim_org_unit": """select * from (values ('A', 'Delivery'), ('B', 'Finance'))
            as t (org_unit_code, department_name)""",
    }
    for name, sql in marts.items():
        duckdb.sql(sql).write_parquet(str(folder / f"{name}.parquet"))
    return folder


def pulled(published: Path) -> list[dict[str, str]]:
    """The pull's rows, by column name."""
    _, target, _ = run(published)
    with target.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_lists_those_employed_and_waiting_three_years_or_more(published: Path) -> None:
    """Exactly three years counts, a day less does not, and leaving before the last day drops."""
    assert [row["employee_id"] for row in pulled(published)] == ["E1", "E3", "E5", "E6"]


def test_columns_hold_the_details_asked_for_and_no_more(published: Path) -> None:
    """Never promoted leaves the promotion date empty; department and title come by code."""
    rows = {row["employee_id"]: row for row in pulled(published)}

    assert list(rows["E1"]) == [
        "employee_id",
        "department_name",
        "job_title",
        "manager_employee_id",
        "last_promotion_date",
        "wait_start_date",
    ]
    assert rows["E3"]["last_promotion_date"] == ""
    assert rows["E3"]["wait_start_date"] == "2021-05-01"
    assert rows["E3"]["manager_employee_id"] == ""
    assert (rows["E6"]["department_name"], rows["E6"]["job_title"]) == ("Finance", "Lead")


def test_nobody_waiting_still_writes_the_columns(published: Path) -> None:
    """An empty result is a file with a header."""
    duckdb.sql(
        "select 'E1' as employee_id, null::date as last_promotion_date,"
        " date '2026-01-01' as wait_start_date"
    ).write_parquet(str(published / "fct_promotion_wait.parquet"))

    as_of, target, count = run(published)

    assert (as_of, count) == (LAST, 0)
    assert target.name == "promotion_wait_2026-11-30.csv"
    assert target.read_text(encoding="utf-8").startswith("employee_id,department_name,")


def test_nothing_published_fails_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The command says why."""
    empty = tmp_path / "published"
    empty.mkdir()
    monkeypatch.setenv("ANALYTICS_PUBLISHED", str(empty))

    assert main([]) == 1

    assert "Pull failed" in capsys.readouterr().err
    assert not (tmp_path / "pulls").exists()


def test_arguments_are_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """There is no date to choose: the list is always as of the last day of the data."""
    assert main(["--date", "2026-01-01"]) == 2
    assert "no arguments" in capsys.readouterr().err
