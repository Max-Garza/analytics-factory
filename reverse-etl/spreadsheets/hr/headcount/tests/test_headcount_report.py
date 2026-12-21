"""The command, with a stand-in for Cube."""

from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from analytics_data import cube
from headcount_report import main


def rows() -> list[dict]:
    """Two months of twelve people."""
    return [
        {
            "workforce_overview.month.month": f"2024-{month}-01T00:00:00.000",
            "workforce_overview.department_name": "A",
            "workforce_overview.location_name": "Here",
            "workforce_overview.headcount": "12",
            "workforce_overview.hires": "1",
            "workforce_overview.exits": "0",
        }
        for month in ("11", "12")
    ]


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A data folder with December's risk list, and Cube answering."""
    monkeypatch.setenv("ANALYTICS_PUBLISHED", str(tmp_path / "published"))
    monkeypatch.setattr(cube, "load", lambda url, query: rows())
    folder = tmp_path / "predictions" / "attrition"
    folder.mkdir(parents=True)
    pd.DataFrame(
        {
            "employee_id": [f"SECRET{number}" for number in range(12)],
            "department_name": "A",
            "location_name": "Here",
            "level": ["high"] * 3 + ["low"] * 9,
        }
    ).to_csv(folder / "flags_2024-12-31.csv", index=False)
    return tmp_path


def report(data_dir: Path) -> Path:
    """Where December's report goes."""
    return data_dir / "reports" / "headcount_2024-12.xlsx"


def test_report_holds_counts_and_no_ids(data_dir: Path) -> None:
    """The default is the last month."""
    assert main([]) == 0

    book = openpyxl.load_workbook(report(data_dir))
    assert book.sheetnames == ["About", "Departments", "Locations", "Trend", "Risk"]
    assert [cell.value for cell in book["Departments"][2]] == ["A", 12, 1, 0]
    assert [cell.value for cell in book["Risk"][2]] == ["Department", "A", 12, 9, 0, 3]
    values = [str(c.value) for sheet in book for line in sheet.iter_rows() for c in line]
    assert not [value for value in values if "SECRET" in value]


def failure(capsys: pytest.CaptureFixture[str], data_dir: Path, *argv: str) -> str:
    """Run a command that must fail and write nothing."""
    assert main(list(argv)) == 1
    assert not list((data_dir / "reports").glob("*"))
    return capsys.readouterr().err


def test_cube_not_running(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Says how to start it."""

    def refuse(url: str, query: dict) -> list[dict]:
        raise cube.CubeError("cannot reach Cube")

    monkeypatch.setattr(cube, "load", refuse)

    assert "pipeline.py serve" in failure(capsys, data_dir)


def test_missing_risk_list_names_the_command(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """November has none."""
    assert "flag_run.py --date 2024-11-30" in failure(capsys, data_dir, "--month", "2024-11")


def test_month_outside_the_data(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The range is named."""
    assert "2024-11 to 2024-12" in failure(capsys, data_dir, "--month", "2030-01")


def test_an_open_workbook_is_reported_and_kept(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Windows refuses to replace a file Excel holds."""
    report(data_dir).parent.mkdir()
    report(data_dir).write_bytes(b"old")

    def locked(source: Path, target: Path) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "replace", locked)

    assert main([]) == 1
    assert "is it open" in capsys.readouterr().err
    assert [file.name for file in report(data_dir).parent.iterdir()] == [report(data_dir).name]
    assert report(data_dir).read_bytes() == b"old"
