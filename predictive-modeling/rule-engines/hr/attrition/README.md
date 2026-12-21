# Attrition risk flag

Marks staff low, medium or high by how many of four rules they meet. [Results](results.md) say
how well it has predicted who left.

| Rule | Met when, on the flag date |
|---|---|
| `early_tenure` | 6 to 17 complete months since hire |
| `low_pay` | salary below a quarter of the way up the pay band |
| `promotion_wait` | 36 or more months since promotion, or since hire if never promoted |
| `new_manager` | manager changed less than 12 months ago |

Run the pipeline first, then from the repository root:

```sh
uv run python predictive-modeling/rule-engines/hr/attrition/flag_run.py
```

`--date YYYY-MM-DD` flags another date; the default is the last date of the data. The list and
`scores.csv` go to `data/predictions/attrition/`, which git ignores.

The flag uses only records entered on or before its date, so a change typed in late is not seen
until then. The list names no one, but an individual's risk is sensitive: share it accordingly.
