"""Chart specifications for the attrition dashboard."""

import altair as alt
import pandas as pd

TYPES = {"voluntary_rate": "Voluntary", "involuntary_rate": "Involuntary"}
# Blue and orange, stepped for each theme; validated for colour-blind separation.
COLOURS = {"light": ["#257de0", "#f47230"], "dark": ["#338ced", "#e76624"]}
SURFACES = {"light": "#ffffff", "dark": "#0e1117"}


def _long(figures: pd.DataFrame, keep: list[str]) -> pd.DataFrame:
    """One row per group and exit type, with a fixed order for the two types."""
    long = figures.melt(
        id_vars=[*keep, "headcount", "voluntary", "involuntary"],
        value_vars=list(TYPES),
        var_name="type",
        value_name="value",
    )
    long["exits"] = long["voluntary"].where(long["type"] == "voluntary_rate", long["involuntary"])
    long["order"] = (long["type"] == "involuntary_rate").astype(int)
    long["type"] = long["type"].map(TYPES)
    return long.drop(columns=["voluntary", "involuntary"])


def _colour(theme: str) -> alt.Color:
    """Colour by exit type, the same whatever is filtered."""
    scale = alt.Scale(domain=list(TYPES.values()), range=COLOURS[theme])
    return alt.Color("type:N", scale=scale, legend=alt.Legend(title=None, orient="top"))


def _tooltip(first: alt.Tooltip) -> list[alt.Tooltip]:
    return [
        first,
        alt.Tooltip("type:N", title="Exits"),
        alt.Tooltip("value:Q", title="Rate", format=".1%"),
        alt.Tooltip("exits:Q", title="Exits, 12 months", format=".0f"),
        alt.Tooltip("headcount:Q", title="Average headcount", format=".0f"),
    ]


def trend(figures: pd.DataFrame, theme: str) -> alt.LayerChart:
    """Lines of the voluntary and involuntary rate by month."""
    base = alt.Chart(_long(figures, ["month"])).encode(
        x=alt.X("month:T", title=None),
        y=alt.Y("value:Q", title="Trailing 12-month rate", axis=alt.Axis(format="%")),
        color=_colour(theme),
    )
    # Invisible points much larger than the line, so that hovering is easy.
    hover = base.mark_circle(size=200, opacity=0).encode(
        tooltip=_tooltip(alt.Tooltip("month:T", title="12 months to", format="%b %Y"))
    )
    return (base.mark_line(strokeWidth=2) + hover).properties(height=300)


def comparison(figures: pd.DataFrame, by: str, title: str, top: float, theme: str) -> alt.Chart:
    """Bars of each group's rate, split by exit type, on a shared scale."""
    long = _long(figures, [by])
    return (
        alt.Chart(long, title=title)
        .mark_bar(size=18, stroke=SURFACES[theme], strokeWidth=2)
        .encode(
            y=alt.Y(f"{by}:N", sort=list(figures[by]), title=None, axis=alt.Axis(labelLimit=200)),
            x=alt.X(
                "value:Q",
                title=None,
                scale=alt.Scale(domain=[0, top]),
                axis=alt.Axis(format="%"),
            ),
            color=_colour(theme),
            order="order:Q",
            tooltip=_tooltip(alt.Tooltip(f"{by}:N", title=title)),
        )
        .properties(height=alt.Step(30))
    )
