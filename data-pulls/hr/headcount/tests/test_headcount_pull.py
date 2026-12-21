"""The pull's date rules, and its query over a few made-up records."""

from datetime import date
from pathlib import Path

import duckdb
import pytest
from headcount_pull import main, run
from headcount_rules import DateOutOfRangeError, pull_date

FIRST, LAST = date(2024, 1, 1), date(2024, 12, 31)


def test_default_is_the_last_date_of_the_data() -> None:
    """Not today."""
    assert pull_date(None, FIRST, LAST) == LAST
    assert pull_date(FIRST, FIRST, LAST) == FIRST


@pytest.mark.parametrize("outside", [date(2023, 12, 31), date(2025, 1, 1)])
def test_date_outside_the_data_is_refused(outside: date) -> None:
    """The message names the range."""
    with pytest.raises(DateOutOfRangeError, match="2024-01-01 to 2024-12-31"):
        pull_date(outside, FIRST, LAST)


@pytest.fixture
def published(tmp_path: Path) -> Path:
    """Two people: one who moved team in June and left on 30 September."""
    folder = tmp_path / "published"
    folder.mkdir()
    marts = {
        "dim_date": "select unnest([date '2024-01-01', date '2024-12-31']) as date_day",
        "dim_employee": """select * from (values
            ('E2', date '2024-03-01', null::date),
            ('E1', date '2024-01-01', date '2024-09-30')
        ) as t (employee_id, hire_date, termination_date)""",
        "fct_job_assignment": """select * from (values
            ('E1', date '2024-01-01', date '2024-06-01', 'A', 'J', 'L', null),
            ('E1', date '2024-06-01', null::date, 'B', 'J', 'L', 'E2'),
            ('E2', date '2024-03-01', null::date, 'A', 'J', 'L', null)
        ) as t (employee_id, effective_date, next_effective_date, org_unit_code, job_code,
                location_code, manager_employee_id)""",
        "dim_job": "select 'J' as job_code, 'Job' as job_title, 1 as job_level",
        "dim_org_unit": """select code as org_unit_code, code || ' team' as org_unit_name,
            'Delivery' as department_name from (values ('A'), ('B')) as t (code)""",
        "dim_location": "select 'L' as location_code, 'Here' as location_name",
    }
    for name, sql in marts.items():
        duckdb.sql(sql).write_parquet(str(folder / f"{name}.parquet"))
    return folder


def rows(published: Path, when: date | None) -> list[str]:
    """The pull's lines, without the header."""
    _, target, _ = run(published, when)
    return target.read_text(encoding="utf-8").splitlines()[1:]


def test_job_is_the_one_in_force_that_day(published: Path) -> None:
    """Before and after the move, ordered by employee."""
    before = rows(published, date(2024, 5, 31))
    after = rows(published, date(2024, 6, 1))

    assert [line.split(",")[0] for line in before] == ["E1", "E2"]
    assert before[0].split(",")[6] == "A"
    assert after[0].split(",")[6] == "B"


def test_last_day_of_employment_is_included(published: Path) -> None:
    """And the next day is not."""
    assert len(rows(published, date(2024, 9, 30))) == 2
    assert len(rows(published, date(2024, 10, 1))) == 1


def test_nobody_employed_still_writes_the_columns(published: Path) -> None:
    """An empty result is a file with a header."""
    duckdb.sql(
        "select 'E1' as employee_id, date '2024-06-01' as hire_date, null::date as termination_date"
    ).write_parquet(str(published / "dim_employee.parquet"))

    _, target, count = run(published, date(2024, 1, 1))

    assert count == 0
    assert target.read_text(encoding="utf-8").startswith("employee_id,hire_date,")


def test_refused_date_writes_nothing(
    published: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The command fails and names the range."""
    monkeypatch.setenv("ANALYTICS_PUBLISHED", str(published))

    assert main(["--date", "2030-01-01"]) == 1

    assert "2024-01-01 to 2024-12-31" in capsys.readouterr().err
    assert not (published.parent / "pulls").exists()
