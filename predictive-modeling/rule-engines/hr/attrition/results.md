# How well the attrition flag predicted

Weakly. People flagged high left at 1.4 to 1.7 times the average rate, but most of them stayed,
and they were only a small part of those who left. It is not strong enough to act on for a
single person.

## Scores

Each date is flagged with what had been entered by then, and checked against voluntary exits in
the next 12 months. The rules were chosen from data up to December 2024.

| Flagged on | All: left | High: share of staff | High: left | High: ratio to all | High: share of leavers |
|---|---|---|---|---|---|
| 2025-01-01 | 14.7% | 9.9% | 24.3% | 1.66 | 16.4% |
| 2025-04-01 | 14.1% | 8.9% | 20.4% | 1.45 | 12.9% |
| 2025-07-01 | 13.4% | 7.9% | 20.5% | 1.53 | 12.1% |
| 2025-10-01 | 14.0% | 9.0% | 19.6% | 1.40 | 12.7% |

| Flagged on | Medium or high: share of staff | Medium or high: share of leavers | Low: left |
|---|---|---|---|
| 2025-01-01 | 47.4% | 59.1% | 11.4% |
| 2025-04-01 | 47.3% | 60.0% | 10.7% |
| 2025-07-01 | 45.5% | 54.4% | 11.2% |
| 2025-10-01 | 49.2% | 55.7% | 12.2% |

- **High** is right about one time in four or five, and misses over 80% of leavers.
- **Medium or high** flags nearly half of staff to catch a little over half of leavers. Picking
  that many at random would catch nearly half.
- **Low** is not safe: about one in nine still left.

## Limitations

- The data is synthetic, and its generator
  [builds in these drivers](../../../../_data-generation/README.md#what-is-built-in).
- The four dates share people and exits, so they are not four independent tests. No uncertainty
  ranges are given.
- Involuntary exits do not count as leaving.
- A promotion's pay rise is entered before its job record, so for a while pay position can look
  higher than it is.
- Pay bands are not dated, and an exit is assumed known on its date.

## Reproduce

From the repository root, with the default seed and scale:

```sh
uv run python -m data_generation generate
uv run python analytics-platform/scripts/pipeline.py run
uv run python predictive-modeling/rule-engines/hr/attrition/flag_run.py
```
