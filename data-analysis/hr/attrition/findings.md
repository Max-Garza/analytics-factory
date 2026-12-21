# What goes with voluntary attrition

Four circumstances go with more voluntary exits: a second half-year in the job, pay in the bottom
quarter of the band, three years or more without promotion, and a new manager in the past year.
These are associations in synthetic data, not proof of cause.

## Basis

- People employed as each month began, January 2022 to December 2024: 35,604 person-months and
  431 voluntary exits, or 14.5% a year. Later months are left unused.
- A rate is monthly exits per person-month, times twelve. The ratio compares a band with everyone
  outside it.
- Each factor is taken as it stood at the start of the month, by effective date.

## Results

| Circumstance | Rate a year | Ratio to the rest | Exits |
|---|---|---|---|
| 6 to 11 months since hire | 23.7% | 1.77 | 78 |
| 12 to 17 months since hire | 17.4% | 1.22 | 51 |
| Salary in the bottom quarter of the pay band | 23.4% | 1.74 | 76 |
| 36 months or more since promotion or hire | 24.5% | 1.93 | 113 |
| New manager under 6 months ago | 19.1% | 1.38 | 75 |
| New manager 6 to 11 months ago | 19.7% | 1.40 | 49 |

- **Tenure** is not a straight line. The first six months are low (7.8%), as are 24 to 35 months
  (8.6%); 36 months or more is back at 16.3%.
- **Pay** matters at the bottom only. The other three quarters run from 12.2% to 15.8%.
- **Promotion** wait is flat up to 35 months (12.5% to 13.1%), then jumps. Among people with 36
  months or more of service the rate is 9.4% under 12 months after promotion, 10.1% at 12 to 23,
  21.1% at 24 to 35 and 24.5% at 36 or more, so for them it rises from two years.
- **Manager change** raises the rate for about a year. Without one in that time it is 13.2%.

## Exit reasons

Reasons cannot explain much. Of voluntary exits over all the data, 15.5% have no reason, 9.3%
say `OTHER` and 10.0% `PERSONAL`. No single stated reason exceeds 14.7% (`MANAGER`).

## Limitations

- The data is synthetic, and its generator
  [builds in these drivers](../../../_data-generation/README.md#what-is-built-in). Finding them
  shows the method works, not that anything is true of real staff.
- Each factor is looked at alone, apart from tenure with promotion wait. They overlap, and no
  uncertainty ranges are given.
- Pay bands are not dated, so every month is compared with the same band.
- Manager history before 2022 is unreliable, and someone with no recorded change counts as
  having none.
- Someone who returned has a new employee ID, so earlier service is not counted.
- Someone hired after the first of a month is left out of that month, including if they left in it.

## Reproduce

From the repository root, with the default seed and scale:

```sh
uv run python -m data_generation generate
uv run python analytics-platform/scripts/pipeline.py run
uv run python data-analysis/hr/attrition/attrition_analysis.py
```

Tables and `drivers.png` go to `data/analysis/attrition/`.
