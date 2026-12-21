"""Tests for judging a plan against the expected one, and the command that does it."""

from collections.abc import Callable
from pathlib import Path

import plans
import pytest

FILES = {
    "apps/screens/alpha/m.yml": """\
models:
  - name: fct_orders
    columns:
      - {name: order_id, description: Key.}
      - {name: wage, description: Pay., config: {meta: {sensitivity: [pay]}}}
  - name: dim_day
    columns: [{name: day, description: Day.}]
""",
    "reports/alpha/weekly/README.md": "# Weekly\n\nOrders.\n",
}
WORK = """\
summary: Two pieces.
reused:
  - {name: model:fct_orders, fit: fits, note: Orders.}
work:
  - id: metrics
    title: Metric
    task: apps
    domain: alpha
    adds: [cube:orders, view:orders, view:orders.total]
    reads: [model:fct_orders.wage]
    definitions: [{term: Total, means: All pay.}]
  - id: report
    title: Report
    task: reports
    domain: alpha
    adds: [work:reports/alpha/pay]
    reads: [view:orders.total]
"""
NOTHING = "summary: There.\nreused:\n  - {name: work:reports/alpha/weekly, fit: fits, note: Yes.}\n"
RENAMED = (
    WORK.replace("view:orders", "view:sales")
    .replace("cube:orders, ", "")
    .replace("alpha/pay", "alpha/wages")
    .replace("id: metrics", "id: sums")
)
_, REPORT = WORK.split("  - id: report")
ONLY_REPORT = WORK[: WORK.index("  - id: metrics")] + "  - id: report" + REPORT


@pytest.fixture
def compare(tmp_path: Path, make_files: Callable[..., dict[str, str]]) -> Callable[..., int]:
    """Compare plans, given as text, with an expected one."""
    files = make_files(FILES)
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")

    def run(expected: str, *actual: str, also: str | None = None) -> int:
        words = []
        for number, text in enumerate((expected, *actual)):
            (tmp_path / f"{number}.yml").write_text(text, encoding="utf-8")
            words.append(str(tmp_path / f"{number}.yml"))
        if also:
            (tmp_path / "also.yml").write_text(also, encoding="utf-8")
            words += ["--or", str(tmp_path / "also.yml")]
        return plans.main(
            ["--root", str(tmp_path), "compare", *words], git=lambda *_: "\0".join(files)
        )

    return run


def test_names_may_differ(compare, capsys: pytest.CaptureFixture[str]) -> None:
    """They are listed for a person to read."""
    assert compare(WORK, RENAMED, WORK) == 0

    out = capsys.readouterr().out
    assert "1.yml: passes" in out
    assert "to read: sums: adds view:sales.total" in out


def test_extra_reading_is_only_noted(compare, capsys: pytest.CaptureFixture[str]) -> None:
    """It does no harm, and neither does another judgment of fit that a person can check."""
    more = WORK.replace(
        "reused:\n", "reused:\n  - {name: model:dim_day, fit: fits, note: Days.}\n"
    ).replace("[model:fct_orders.wage]", "[model:fct_orders.wage, model:dim_day]")
    differs = WORK.replace("fit: fits", "fit: differs")

    assert compare(WORK, more, differs) == 0
    out = capsys.readouterr().out
    assert "to read: also uses model:dim_day" in out
    assert "to read: says that model:fct_orders is 'differs', expected 'fits'" in out


@pytest.mark.parametrize(
    ("expected", "actual", "failure"),
    [
        (
            WORK,
            ONLY_REPORT.replace("[view:orders.total]", "[model:fct_orders.wage]"),
            "missing: apps/alpha: metrics",
        ),
        (
            ONLY_REPORT.replace("[view:orders.total]", "[model:fct_orders.wage]"),
            WORK,
            "not expected: apps/alpha: metrics",
        ),
        (
            WORK,
            WORK.replace("[view:orders.total]", "[model:fct_orders.wage]"),
            "report: expected after [apps/alpha: metrics], got after []",
        ),
        (WORK, WORK.replace("fct_orders.wage", "fct_orders.order_id"), "is not flagged 'pay'"),
        (WORK, NOTHING, "expected work to do, got nothing to build"),
        (
            NOTHING,
            "summary: None.\nblockers: [{missing: A., ask: B., looked_in: "
            "[domains/alpha/README.md]}]\n",
            "expected nothing to build, got a blocked plan",
        ),
        (
            NOTHING,
            NOTHING.replace("work:reports/alpha/weekly", "model:dim_day"),
            "does not use work:reports/alpha/weekly",
        ),
        (WORK, WORK.replace("[view:orders.total]", "[view:none.x]"), "'view:none.x' does not"),
    ],
)
def test_other_differences_fail(
    expected: str, actual: str, failure: str, compare, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each is named."""
    assert compare(expected, actual) == 1
    assert failure in capsys.readouterr().out


def test_a_refusal_can_be_expected(compare, capsys: pytest.CaptureFixture[str]) -> None:
    """Then any plan is wrong, and having none is right."""
    refused = "refused: needs-clarification\n"

    assert compare(refused) == 0
    assert compare(refused, WORK) == 1
    assert "must be refused" in capsys.readouterr().out
    assert compare(WORK) == 1
    assert "there is no plan" in capsys.readouterr().out


def test_a_second_plan_can_be_accepted(compare) -> None:
    """Two plans may be equally good."""
    direct = ONLY_REPORT.replace("[view:orders.total]", "[model:fct_orders.wage]")

    assert compare(WORK, direct) == 1
    assert compare(WORK, direct, also=direct) == 0


def test_an_outdated_expectation_is_reported(compare, capsys: pytest.CaptureFixture[str]) -> None:
    """What it adds may have been built since."""
    built = WORK.replace("work:reports/alpha/pay", "work:reports/alpha/weekly")

    assert compare(built, WORK) == 1
    assert "outdated" in capsys.readouterr().err
