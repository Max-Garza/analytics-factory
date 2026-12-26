# Building Streamlit apps

## Pick a template

| The user wants to | Copy | Into |
|---|---|---|
| Look at figures: filter, chart, read | `templates/dashboard/` | `dashboards/<domain>/<app>/` |
| Change data others rely on | `templates/write_tool/` | `write-tools/<domain>/<app>/` |

An app that does both is two apps. The domain that owns the data owns the app; declare the
others that depend on it in an `ownership.yml`.

## Rules

- **Load once per session.** Read everything through one `load` function passed to
  `load_once`. Filtering and editing work on what is in memory. Never re-read on interaction,
  and never tell the user to restart the app; reloading the page starts a new session.
- **Offer fixed periods for a metric that cannot be combined.** A median, a distinct count or a
  rate over chosen months must come from Cube for exactly those months: never combine the
  answers for single months. So `load` asks Cube once for each period the page offers, such as
  all months, the last 3, 6 or 12, and each year, quarter and month, and the page picks from
  what it loaded. Free ranges, such as February to June, cannot be offered; say so in the app's
  `README.md`.
- **Save in bulk.** Edit through `bulk_editor`, which writes only when Save is pressed. Never
  write on each edit.
- **Never open the warehouse.** It blocks the pipeline. Read published marts, or ask Cube for
  business metrics, both with `analytics-platform/libs/analytics_data/`.
- **Keep decisions pure.** Put them in a module beside `app.py`, and keep `app.py` to reading,
  drawing and saving. Name the module after the app: tests import every app's modules into one
  process, so two called `core.py` would collide.

The helpers are in `analytics-platform/libs/analytics_streamlit/`. Code a second app needs
goes there.

## Check an app

- Run it from the repository root, where `.streamlit/config.toml` keeps it on this machine:
  `uv run python -m streamlit run <path to app.py>`
- Test the pure module directly, and the page with `streamlit.testing.v1.AppTest`, as the
  templates' `tests/` do. It cannot type into an editable table, so test what a save writes
  through the pure functions.
- A check that needs published data takes the `build_dir` fixture; the check command then
  runs it against a real build.
