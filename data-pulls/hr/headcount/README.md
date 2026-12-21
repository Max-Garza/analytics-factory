# Headcount pull

Everyone employed on a date, one row per employment record: ID, hire date, job, level,
department, team, location and manager ID, as they stood that day. It holds no names, contact
details or pay.

Run the pipeline first, then from the repository root:

```sh
uv run python data-pulls/hr/headcount/headcount_pull.py --date 2026-06-30
```

Without `--date` it reports the last date of the data, not today. The CSV goes to `data/pulls/`,
which git ignores.

- Someone is employed on a date if they were hired on or before it and had not left before it,
  so their last day counts. At a month end the row count equals Cube's headcount.
- Job details follow effective dates, including changes typed in later.
- Someone who returned has a new employee ID.
