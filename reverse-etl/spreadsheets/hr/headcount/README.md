# Headcount report

An `.xlsx` file for one month: headcount at month end and hires and exits, by department and
location, with a 12-month trend and staff counts by attrition risk level.

From the repository root, run the pipeline and write the risk list, then start Cube:

```sh
uv run python analytics-platform/scripts/pipeline.py run
uv run python predictive-modeling/rule-engines/hr/attrition/flag_run.py
uv run python analytics-platform/scripts/pipeline.py serve
```

In a second terminal:

```sh
uv run python reverse-etl/spreadsheets/hr/headcount/headcount_report.py
```

`--month YYYY-MM` reports another month; write its risk list first with
`flag_run.py --date` and the month's last day. The file goes to `data/reports/`.

- Figures come from Cube. The report holds no names, IDs or pay.
- Risk counts are withheld for groups under 10 people, and for enough others that they cannot be
  worked out by subtraction.
- The [risk flag](../../../../predictive-modeling/rule-engines/hr/attrition/results.md) predicts
  weakly.
