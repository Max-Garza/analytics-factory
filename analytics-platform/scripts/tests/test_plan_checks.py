"""Tests for checking plans, over a made-up catalog."""

import pytest
from catalog import Catalog, Entry, Limitation, Part
from plan_checks import Review, check_plan
from plan_format import read_plan
from registry import Registry, parse_registry

DOCUMENT = "domains/alpha/sources/shop.md"
CATALOG = Catalog(
    {
        entry.name: entry
        for entry in (
            Entry("table:shop/orders", "loads/feeds/shop/source.yml", complete=False),
            Entry(
                "model:stg_orders",
                "apps/screens/alpha/stg_orders.sql",
                parts={"order_id": Part()},
                reads=("table:shop/orders",),
                complete=False,
            ),
            Entry("seed:regions", "apps/screens/alpha/regions.csv", parts={"region": Part("R.")}),
            Entry(
                "model:fct_orders",
                "apps/screens/alpha/fct_orders.sql",
                parts={"order_id": Part("Key."), "wage": Part("Pay.", ("pay",))},
                reads=("model:stg_orders", "seed:regions"),
            ),
            Entry(
                "cube:orders",
                "apps/screens/alpha/orders.yml",
                parts={"count": Part("Orders."), "rate": Part("Rate.")},
                reads=("model:fct_orders",),
            ),
            Entry(
                "view:sales",
                "apps/screens/alpha/sales.yml",
                parts={
                    "count": Part("Orders.", origin="cube:orders.count"),
                    "rate": Part("Rate.", origin="cube:orders.rate"),
                },
                reads=("cube:orders",),
            ),
            Entry("work:reports/alpha/weekly", "reports/alpha/weekly/README.md"),
        )
    },
    (Limitation(DOCUMENT, "Some orders have no region."),),
    {DOCUMENT: "# Shop\n\nHolds orders and refund rows.\n"},
)


@pytest.fixture
def registry(snapshot: dict[str, str]) -> Registry:
    """The made-up tasks ``reports``, ``apps`` and ``loads``."""
    return parse_registry(snapshot)[0]


@pytest.fixture
def check(registry: Registry):
    """Check a plan given as its pieces of work and other fields."""

    def run(*work: dict, **others: object) -> Review:
        read = {name.partition(".")[0] for item in work for name in item.get("reads", [])}
        read |= {n.partition(".")[0] for item in work for n in item.get("reads_current", [])}
        reused = [
            {"name": name, "fit": "fits", "note": "It fits."}
            for name in sorted(read & set(CATALOG.entries))
        ]
        data = {"summary": "A plan.", "work": list(work), "reused": reused} | others
        plan, problems = read_plan(data)
        assert problems == []
        return check_plan(plan, CATALOG, registry)

    return run


def report(name: str = "report", **others: object) -> dict:
    """Describe a new report."""
    return {
        "id": name,
        "title": "A report",
        "task": "reports",
        "domain": "alpha",
        "adds": [f"work:reports/alpha/{name}"],
    } | others


def metrics(name: str = "metrics", **others: object) -> dict:
    """Describe a new view with one metric."""
    return {
        "id": name,
        "title": "A metric",
        "task": "apps",
        "domain": "alpha",
        "adds": ["view:new", "view:new.total"],
        "reads": ["model:fct_orders.order_id"],
        "definitions": [{"term": "Total", "means": "All orders."}],
    } | others


def model(name: str = "model", **others: object) -> dict:
    """Describe a new model."""
    return {
        "id": name,
        "title": "A model",
        "task": "apps",
        "domain": "alpha",
        "adds": ["model:fct_new"],
        "reads": ["model:stg_orders"],
        "row": "One refund.",
        "keys": ["Refund number"],
        "joins": ["None"],
    } | others


def found(review: Review) -> str:
    """Return a review's problems as one text."""
    return "\n".join(review.problems)


def test_nothing_to_build_is_a_valid_plan(check) -> None:
    """What exists may be all that is needed."""
    reused = [{"name": "work:reports/alpha/weekly", "fit": "fits", "note": "Shows it."}]

    assert check(reused=reused) == Review()
    assert "is not blocked" in found(check())


def test_what_exists_is_not_added_and_what_does_not_is_not_changed(check) -> None:
    """Either mistake means the catalog was not used."""
    assert "'model:fct_orders' already exists" in found(check(model(adds=["model:fct_orders"])))
    assert "'view:sales.count' already exists" in found(check(metrics(adds=["view:sales.count"])))
    assert "'model:fct_new' does not exist" in found(
        check(model(adds=[], changes=["model:fct_new"]))
    )


def test_unknown_names_are_reported_together_with_similar_ones(check) -> None:
    """Every one is listed in one run."""
    text = found(check(report(reads=["view:sales.counts", "model:fct_order", "view:nothing.x"])))

    assert "'view:sales.counts' does not exist, and nothing in the plan adds it; similar: " in text
    assert "view:sales.count" in text
    assert "similar: model:fct_orders" in text
    assert "'view:nothing.x' does not exist" in text


def test_an_undocumented_column_is_only_a_warning(check) -> None:
    """The file does not say that it is not there."""
    review = check(report(reads=["model:stg_orders.region"]))

    assert review.problems == ()
    assert "'model:stg_orders.region' could not be confirmed" in review.warnings[0]
    assert "does not exist" in found(check(report(reads=["model:fct_orders.region"])))


@pytest.mark.parametrize(
    ("work", "expected"),
    [
        (report(task="cooking"), "'cooking' is not a task type; use: reports, apps, loads"),
        (report(domain="beta"), "'beta' is not a domain; use: master, alpha"),
        (metrics(task="reports"), "'view:new' belongs to apps, not to reports"),
        (report(adds=[], changes=["cube:orders.rate"]), "belongs to apps, not to reports"),
        (report(adds=["work:reports/master/x"]), "must be a folder directly in reports/alpha/"),
        (report(adds=["work:reports/alpha/x/y"]), "must be a folder directly in reports/alpha/"),
        (report(adds=[]), "must add, change, record or diagnose something"),
        (report(name="Bad_Name"), "lowercase words joined by hyphens"),
        (report(flags=["risky"]), "'risky' is not a flag; use: pay, personal"),
        (model(row=""), "a new model needs 'row'"),
        (model(keys=[]), "a new model needs 'keys'"),
        (model(joins=[]), "a new model needs 'joins'"),
        (metrics(definitions=[]), "a new metric needs 'definitions'"),
        (metrics(adds=["view:new"]), "list the members that 'view:new' adds"),
        (metrics(adds=["view:new.total"]), "adds 'view:new.total', but 'view:new' does not exist"),
        (report(records=["model:fct_orders"]), "'records' names a seed or a table"),
    ],
)
def test_incomplete_or_misplaced_work_is_reported(work: dict, expected: str, check) -> None:
    """Each mistake is named with the work it is in."""
    assert expected in found(check(work))


def test_two_pieces_of_work_cannot_be_the_same(check) -> None:
    """Neither by identifier nor by what they deliver."""
    text = found(check(report(), report()))

    assert "report: two pieces of work have this identifier" in text
    assert "'work:reports/alpha/report' is already delivered by report" in text


def test_order_follows_what_is_read(check) -> None:
    """The plan may list work in any order; ties keep it."""
    review = check(
        report(reads=["view:new.total"]),
        report("other", reads=["model:fct_orders"]),
        metrics(reads=["model:fct_new"]),
        model(),
    )

    assert review.problems == ()
    assert [item.id for item in review.order] == ["other", "model", "metrics", "report"]
    assert review.blocked_by == {
        "report": ("metrics",),
        "other": (),
        "metrics": ("model",),
        "model": (),
    }


def test_work_waits_only_for_the_part_it_reads(check) -> None:
    """Adding one metric to a view does not hold up a report on another."""
    added = metrics(adds=["view:sales.total"])

    assert check(added, report(reads=["view:sales.count"])).blocked_by["report"] == ()
    assert check(added, report(reads=["view:sales"])).blocked_by["report"] == ("metrics",)
    assert check(added, report(reads=["view:sales.total"])).blocked_by["report"] == ("metrics",)


def write_tool(**others: object) -> tuple[dict, dict, dict]:
    """Describe a seed, the tool that fills it and the model change that uses it."""
    seed = model("table", adds=["seed:groups"], reads=[], row="", keys=[], joins=[])
    tool = report("tool", records=["seed:groups"], **others)
    change = model("use", adds=[], changes=["model:fct_orders"], reads=["seed:groups"])
    return change, tool, seed


def test_a_write_tool_comes_between_two_pieces_of_modeling(check) -> None:
    """The model needs both the table and what people recorded in it."""
    review = check(*write_tool())

    assert review.problems == ()
    assert [item.id for item in review.order] == ["table", "tool", "use"]
    assert review.blocked_by["use"] == ("tool", "table")


def test_a_circle_is_reported_and_can_be_broken(check) -> None:
    """The tool lists values from the model that will change."""
    circle = check(*write_tool(reads=["model:fct_orders"]))
    broken = check(*write_tool(reads_current=["model:fct_orders"]))

    assert "wait for each other: " in found(circle)
    assert "tool -> use -> tool" in found(circle) or "use -> tool -> use" in found(circle)
    assert "reads_current" in found(circle)
    assert circle.order == ()
    assert broken.problems == ()
    assert [item.id for item in broken.order] == ["table", "tool", "use"]


def test_tables_cannot_be_built_from_each_other(check) -> None:
    """Different columns give the work an order, but the models still form a circle."""
    lookup = model("lookup", adds=["model:lookup"], reads=["model:fct_orders.order_id"])
    column = model("column", adds=["model:fct_orders.group"], reads=["model:lookup"])
    upstream = model("lookup", adds=["model:lookup"], reads=["model:stg_orders"])
    existing = model("early", adds=["model:stg_orders.late"], reads=["model:fct_orders"])

    assert "'model:lookup' would be built from 'model:fct_orders'" in found(check(lookup, column))
    assert check(upstream, column).problems == ()
    assert "'model:stg_orders' would be built from 'model:fct_orders'" in found(check(existing))


def test_everything_read_must_be_judged(check) -> None:
    """Relying on something without saying whether it fits hides a decision."""
    text = found(check(report(reads=["view:sales.count"]), reused=[]))

    assert "list view:sales under 'reused' and say if it fits" in text


def test_a_part_the_plan_itself_adds_is_not_judged(check) -> None:
    """There is nothing to say yet about whether a new column fits."""
    column = model("column", adds=["model:fct_orders.new_part"])
    use = report(reads=["model:fct_orders.new_part"])

    review = check(
        column, use, reused=[{"name": "model:stg_orders", "fit": "fits", "note": "Yes."}]
    )

    assert review.problems == ()
    assert review.blocked_by["report"] == ("column",)


def test_a_difference_needs_an_answer(check) -> None:
    """Saying that a definition differs and stopping there helps nobody."""
    reused = [{"name": "view:sales.count", "fit": "differs", "note": "Counts returns."}]
    question = [{"ask": "Do returns count?", "to": "requester"}]

    assert "needs work or a question" in found(check(reused=reused))
    assert check(reused=reused, questions=question).problems == ()


def test_a_question_names_only_work_in_the_plan(check) -> None:
    """Its `about` lists identifiers of the plan's work, so a typo cannot hide a question."""
    use = report(reads=["model:fct_orders.order_id"])
    known = [{"ask": "Who reads it?", "to": "requester", "about": ["report"]}]
    unknown = [{"ask": "Who reads it?", "to": "requester", "about": ["reprot"]}]

    assert check(use, questions=known).problems == ()
    assert "'reprot' in 'about' is not a piece of work here" in found(check(use, questions=unknown))


def test_known_problems_are_quoted(check) -> None:
    """A limitation nobody recorded may be made up."""
    problem = {
        "name": "model:fct_orders",
        "fit": "known-problem",
        "note": "Matters for regions.",
        "document": DOCUMENT,
        "says": "Some orders have no region.",
    }

    assert check(reused=[problem]).problems == ()
    invented = problem | {"says": "Half the orders are wrong."}
    assert "does not list the limitation 'Half" in found(check(reused=[invented]))
    unnamed = {key: value for key, value in problem.items() if key != "document"}
    assert "'no document' does not list" in found(check(reused=[unnamed]))


def test_missing_data_blocks_the_whole_plan(check) -> None:
    """It names the documents that were checked."""
    blocker = {"missing": "Training.", "looked_in": [DOCUMENT], "ask": "Who holds it?"}

    assert check(blockers=[blocker]).problems == ()
    assert "a plan with blockers has no work" in found(check(report(), blockers=[blocker]))
    unread = blocker | {"looked_in": ["domains/alpha/none.md"]}
    assert "no domain document 'domains/alpha/none.md'" in found(check(blockers=[unread]))


def test_only_described_data_can_be_loaded(check) -> None:
    """A source is known when a domain document mentions the data."""
    load = {"id": "load", "title": "Load", "task": "loads", "domain": "alpha"}

    known = load | {"adds": ["table:shop/refund"], "described_in": DOCUMENT}
    assert check(known).problems == ()
    unknown = load | {"adds": ["table:shop/training"], "described_in": DOCUMENT}
    assert "has no known source" in found(check(unknown))
    assert "has no known source" in found(check(load | {"adds": ["table:shop/refund"]}))


def test_nothing_relies_on_what_is_being_diagnosed(check) -> None:
    """That includes other names for it, corrections and what it is built from."""
    finding = report("finding", diagnoses=["view:sales.rate"], reads=["model:fct_orders"])

    for name in ("view:sales.rate", "view:sales", "cube:orders.rate"):
        text = found(check(finding, report(reads=[name])))
        assert f"report: '{name}' is in doubt until the diagnosis is done" in text
    for name in ("cube:orders.rate", "model:fct_orders"):
        fix = metrics("fix", adds=[], changes=[name], reads=[])
        assert f"fix: '{name}' is in doubt" in found(check(finding, fix))
    assert check(finding, report(reads=["view:sales.count"])).problems == ()


def test_doubt_spreads_to_what_is_built_from_a_model(check) -> None:
    """A view two steps away shows the same wrong rows."""
    finding = report("finding", diagnoses=["model:stg_orders"])

    assert "'view:sales.count' is in doubt" in found(
        check(finding, report(reads=["view:sales.count"]))
    )


def test_flags_follow_the_data(check) -> None:
    """Nobody has to remember them, and nobody can leave them out."""
    review = check(
        metrics(reads=["model:fct_orders.wage"]),
        metrics("more", adds=["view:next", "view:next.x"], reads=["view:new.total"]),
        report(reads=["view:next.x"], flags=["personal"]),
        report("plain", reads=["model:fct_orders.order_id"]),
        report("whole", reads=["model:fct_orders"]),
    )

    assert review.problems == ()
    assert review.flags == {
        "metrics": ("pay",),
        "more": ("pay",),
        "report": ("pay", "personal"),
        "plain": (),
        "whole": ("pay",),
    }


def test_a_change_names_what_else_it_affects(check) -> None:
    """Others rely on it and were not asked."""
    whole = check(model(adds=[], changes=["model:fct_orders"]))
    part = check(metrics(adds=[], changes=["cube:orders.rate"]))

    assert whole.affects == {"model": ("cube:orders", "view:sales")}
    assert part.affects == {"metrics": ("view:sales.rate",)}
    assert check(report(reads=["view:sales.count"])).affects == {}


def test_work_of_another_request_can_be_relied_on(check) -> None:
    """Until it exists, when it is simply reused."""
    waiting = report(reads=["model:fct_other"])

    assert "'model:fct_other' does not exist" in found(check(waiting))
    assert check(waiting, shared=[{"name": "model:fct_other", "issue": 7}]).problems == ()
    merged = [{"name": "model:fct_orders", "issue": 7}]
    assert "exists now: move it to 'reused'" in found(check(report(), shared=merged))
    both = [{"name": "model:fct_new", "issue": 7}]
    assert "is also added here" in found(check(model(), shared=both))
