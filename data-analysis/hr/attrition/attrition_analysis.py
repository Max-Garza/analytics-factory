"""Write the attrition driver tables and charts.

Usage: ``uv run python data-analysis/hr/attrition/attrition_analysis.py``
"""

import sys
from pathlib import Path

import matplotlib
import pandas as pd
from analytics_data.published import MissingDataError, published_dir, read_published
from attrition_factors import (
    FACTORS,
    LAST_MONTH,
    exit_reasons,
    person_months,
    rates,
    tenure_at_exit,
)

matplotlib.use("Agg")

from matplotlib import pyplot  # noqa: E402

BLUE, INK, MUTED = "#257de0", "#191919", "#666666"


def tables(published: Path) -> dict[str, pd.DataFrame]:
    """Compute every table from the published marts.

    Raises:
        MissingDataError: If a mart has not been published.
    """
    read = lambda name: read_published(name, published)  # noqa: E731
    people = person_months(
        read("fct_employee_month"),
        read("dim_employee"),
        read("fct_job_assignment"),
        read("fct_compensation"),
        read("dim_job"),
    )
    terminations = read("fct_termination")
    result = {factor: rates(people, [factor]) for factor in FACTORS}
    months, exits = len(people), int(people["left"].sum())
    result["overall"] = pd.DataFrame(
        {
            "person_months": [months],
            "exits": [exits],
            "annual_rate": [round(12 * exits / months, 4)],
        }
    )
    result["tenure_by_promotion_wait"] = rates(people, ["tenure", "promotion_wait"])
    result["exit_reasons"] = exit_reasons(terminations)
    result["tenure_at_exit"] = tenure_at_exit(terminations)
    return result


def draw(results: dict[str, pd.DataFrame], target: Path) -> None:
    """Chart each factor's rate by band against the rate for everyone."""
    first = results["tenure"]
    overall = 12 * first["exits"].sum() / first["person_months"].sum()
    top = max(results[factor]["annual_rate"].max() for factor in FACTORS) * 1.15
    figure, axes = pyplot.subplots(len(FACTORS), 1, figsize=(8, 11), layout="constrained")
    for axis, (factor, (title, _, _)) in zip(axes, FACTORS.items(), strict=True):
        table = results[factor]
        bars = axis.barh(table[factor].astype(str), table["annual_rate"], color=BLUE, height=0.6)
        axis.bar_label(
            bars,
            labels=["" if pd.isna(rate) else f"{rate:.0%}" for rate in table["annual_rate"]],
            padding=4,
            color=INK,
        )
        axis.axvline(overall, color=MUTED, linestyle="--", linewidth=1)
        axis.set_title(title, loc="left", color=INK)
        axis.invert_yaxis()
        axis.set_xlim(0, top)
        axis.xaxis.set_major_formatter(lambda value, _: f"{value:.0%}")
        axis.spines[["top", "right", "bottom"]].set_visible(False)
        axis.tick_params(colors=MUTED, length=0)
    figure.suptitle(
        f"Voluntary exits per year, to {LAST_MONTH:%B %Y} (dashed: everyone, {overall:.0%})",
        color=INK,
    )
    figure.savefig(target, dpi=120)
    pyplot.close(figure)


def run(published: Path) -> Path:
    """Write the tables and chart beside the published data, which git ignores.

    Returns:
        The folder written.

    Raises:
        MissingDataError: If a mart has not been published. Nothing is written.
    """
    results = tables(published)
    folder = published.parent / "analysis" / "attrition"
    folder.mkdir(parents=True, exist_ok=True)
    for name, table in results.items():
        table.to_csv(folder / f"{name}.csv", index=False, lineterminator="\n")
    draw(results, folder / "drivers.png")
    return folder


def main() -> int:
    """Run over the repository's published data."""
    try:
        folder = run(published_dir())
    except MissingDataError as error:
        print(f"Analysis failed: {error}", file=sys.stderr)
        return 1
    print(f"Tables and chart written to {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
