# Data generation

Python that generates fictional source-system data as Parquet. The data imitates real systems,
including their quality problems; it is not an analytical model. The company, its places and
its people are invented.

## Run it

```sh
uv run python -m data_generation generate
```

This writes about 1,200 current staff, 2,100 to 2,200 employment records and 50,000 job
applications covering 2022-01-01 to 2026-11-30, in a few seconds. `--scale 0.1` makes a smaller
set and `--seed` a different one. The same code, seed and scale always give the same data.

| Output | Holds |
|---|---|
| `data/landing/mdm/` | Org units, locations and calendar, as a data vault |
| `data/landing/hris/` | Employees, jobs, pay and exits, normalized and effective-dated |
| `data/landing/ats/` | Candidates, requisitions, applications and their activity log |
| `data/answer_key/` | True identities and every injected problem, for scoring your work |

Pipelines should read only `data/landing/`. Each run replaces both folders. The source
documents, with every table and column, are linked from each domain's README.

## What is built in

- Quality problems: no shared identifier between systems, duplicate candidates, rehires under a
  new identifier, missing or vague exit reasons, back-dated job changes, retired org unit codes
  and free-text locations.
- Hiring drop-offs: withdrawals when interview scheduling is slow, more offers declined in one
  location, and accepted offers that never start.
- Attrition drivers: early tenure, low pay within band, overdue promotion and a recent manager
  change, with enough chance that no rule predicts every exit.

## Change it

Rates and sizes are in [`settings.py`](src/data_generation/settings.py) and columns in
[`tables.py`](src/data_generation/tables.py). After a change:

1. Run `uv run python -m data_generation docs` to update the source documents.
2. Run the check command. It measures every drop-off and problem, and fails if the data changed
   until you record the new fingerprint in
   [`test_determinism.py`](tests/test_determinism.py).
3. Rerun the analyses and rule engines whose committed notes quote the data, and update them.

The generator stays whole when the demo is cleared, so the data can always be made again.
