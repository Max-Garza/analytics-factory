"""Tests for the catalog, over a made-up repository with made-up tasks."""

import re

import catalog
import pytest
from catalog import Catalog, build_catalog, describe
from registry import parse_registry

SQL = "select * from {{ ref('stg_orders') }} join {{ ref('regions') }} using (region)\n"
EXTRA = {
    "loads/feeds/web-shop/ownership.yml": "primary_domain: alpha\n",
    "loads/feeds/web-shop/source.yml": "path: landing/shop\ntables:\n  - orders\n",
    "apps/screens/alpha/_models.yml": """\
version: 2
models:
  - name: fct_orders
    description: One row
      per order.
    columns:
      - name: order_id
        description: Key.
      - name: wage
        description: Pay of the seller.
        config:
          meta:
            sensitivity: [pay]
  - name: stg_orders
    columns:
      - name: order_id
seeds:
  - name: regions
    columns:
      - name: region
        description: Name.
""",
    "apps/screens/alpha/fct_orders.sql": SQL,
    "apps/screens/alpha/stg_orders.sql": "select * from {{ source('web_shop', 'orders') }}\n",
    "apps/screens/alpha/int_plain.sql": "select 1\n",
    "apps/screens/alpha/regions.csv": "region\n",
    "apps/screens/alpha/metrics.yml": """\
cubes:
  - name: orders
    description: Orders.
    sql: SELECT * FROM read_parquet('fct_orders.parquet')
    dimensions:
      - {name: order_id, sql: order_id, type: string, public: false}
      - {name: region, description: Where., sql: region, type: string}
    measures:
      - name: count
        description: Orders placed.
        type: count
      - name: average_wage
        description: Average pay.
        type: avg
        meta: {sensitivity: [pay]}
views:
  - name: picked
    description: Some members.
    cubes:
      - join_path: things.orders
        prefix: true
        includes: [count, {name: average_wage, alias: pay}]
  - name: everything
    cubes:
      - join_path: orders
        includes: "*"
        excludes: [region]
""",
    "reports/alpha/weekly/README.md": "# Weekly report\n\nWhat was\nsold.\n\nMore.\n",
    "reports/alpha/weekly/tests/README.md": "# Not work\n",
    "reports/templates/sample/README.md": "# Not work\n",
    "domains/alpha/sources/shop.md": """\
# Shop

## Known limitations

- Some orders have
  no region.
- Prices are rounded.

## Tables

- Not a limitation.
""",
}


def build(files: dict[str, str]) -> Catalog:
    """Build a catalog that must have no problems."""
    registry, _ = parse_registry(files)
    built, problems = build_catalog(files, registry)
    assert problems == []
    return built


@pytest.fixture
def built(make_files) -> Catalog:
    """The catalog of the made-up repository."""
    return build(make_files(EXTRA))


def test_every_kind_is_listed_with_its_domain(built: Catalog) -> None:
    """Hidden files, tests, templates and empty domain folders are not work."""
    assert set(built.entries) == {
        "table:web-shop/orders",
        "model:fct_orders",
        "model:stg_orders",
        "model:int_plain",
        "seed:regions",
        "cube:orders",
        "view:picked",
        "view:everything",
        "work:reports/alpha/weekly",
    }
    assert {entry.domain for entry in built.entries.values()} == {"alpha"}
    assert built.entries["work:reports/alpha/weekly"].description == (
        "Weekly report: What was sold."
    )


def test_models_show_columns_and_what_they_read(built: Catalog) -> None:
    """A model is complete only when every column is described."""
    mart, staging = built.entries["model:fct_orders"], built.entries["model:stg_orders"]

    assert (mart.description, mart.layer, mart.complete) == ("One row per order.", "screens", True)
    assert mart.path == "apps/screens/alpha/fct_orders.sql"
    assert mart.reads == ("model:stg_orders", "seed:regions")
    assert mart.parts["wage"].sensitivity == ("pay",)
    assert (staging.complete, staging.reads) == (False, ("table:web-shop/orders",))
    assert not built.entries["model:int_plain"].complete


def test_views_show_their_cubes_members(built: Catalog) -> None:
    """Renamed, prefixed and excluded members are followed; hidden ones are left out."""
    picked, everything = built.entries["view:picked"], built.entries["view:everything"]

    assert built.entries["cube:orders"].reads == ("model:fct_orders",)
    assert set(built.entries["cube:orders"].parts) == {"region", "count", "average_wage"}
    assert set(picked.parts) == {"orders_count", "orders_pay"}
    assert picked.parts["orders_pay"] == catalog.Part(
        "Average pay.", ("pay",), "cube:orders.average_wage"
    )
    assert picked.reads == ("cube:orders",)
    assert set(everything.parts) == {"count", "average_wage"}


def test_readers_are_followed_to_the_end(built: Catalog) -> None:
    """What is built from a table includes what is built from that."""
    assert set(built.readers("model:stg_orders")) == {
        "model:fct_orders",
        "cube:orders",
        "view:picked",
        "view:everything",
    }
    assert built.readers("view:picked") == ()


def test_known_limitations_are_quoted(built: Catalog) -> None:
    """Wrapped bullets are joined, and other lists ignored."""
    path = "domains/alpha/sources/shop.md"
    assert built.limitations == (
        catalog.Limitation(path, "Some orders have no region."),
        catalog.Limitation(path, "Prices are rounded."),
    )


def test_task_names_do_not_matter(make_files) -> None:
    """The same files are found under a task of another name."""
    files = {
        re.sub(r"^(tasks/)?apps\b", r"\1shapes", path): text
        for path, text in make_files(EXTRA).items()
    }
    files["tasks/registry.yml"] = files["tasks/registry.yml"].replace("apps:", "shapes:")

    assert "model:fct_orders" in build(files).entries
    assert build(files).entries["view:picked"].task == "shapes"


def test_no_tasks_give_an_empty_catalog(snapshot: dict[str, str]) -> None:
    """A cleared repository still has a catalog, and it says so."""
    empty = build(snapshot | {"tasks/registry.yml": "tasks: {}\n"})

    assert empty.entries == {}
    assert "empty" in describe(empty)


def test_all_problems_are_reported_together(make_files) -> None:
    """An unreadable file, two entries with one name and marks nobody knows."""
    path = "apps/screens/alpha/_models.yml"
    files = make_files(
        EXTRA
        | {
            "reports/alpha/broken.yml": "a: [",
            "reports/alpha/more.yml": "cubes:\n  - name: orders\n",
            path: EXTRA[path].replace("[pay]", "[secret]"),
            "apps/screens/master/m.yml": (
                "models:\n  - name: odd\n    config: {meta: {sensitivity: pay}}\n"
            ),
        }
    )
    _, problems = build_catalog(files, parse_registry(files)[0])

    text = "\n".join(problems)
    assert len(problems) == 4
    assert "reports/alpha/broken.yml: invalid YAML" in text
    assert "cube:orders: is in both apps/screens/alpha/metrics.yml and reports/alpha/more" in text
    assert "fct_orders.wage: 'secret' is not one of: pay, personal" in text
    assert "odd: 'sensitivity' must be a list" in text


def test_the_description_shows_marks_and_gaps(built: Catalog) -> None:
    """The planner reads this, so it must not hide what is uncertain."""
    text = describe(built)

    assert ".wage [pay]: Pay of the seller." in text
    assert "Not every column is documented" in text
    assert "domains/alpha/sources/shop.md: Prices are rounded." in text
    assert "never safe" in text
    assert len(catalog.to_data(built)["entries"]) == len(built.entries)


def test_a_seed_without_rows_is_said_to_be_empty(make_files) -> None:
    """Whatever reads it works, but does nothing yet."""
    filled = {"apps/screens/alpha/regions.csv": "region\nNorth\n"}

    assert "It has no rows yet." in describe(build(make_files(EXTRA)))
    assert "It has no rows yet." not in describe(build(make_files(EXTRA | filled)))
