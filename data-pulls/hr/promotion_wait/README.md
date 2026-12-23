# Promotion wait pull

Everyone employed on the last day of the data who has waited three years or more for a
promotion, one row per employment record: ID, department, job title, manager ID, the date of the
last promotion and the date the wait started. It holds no names, contact details or pay. It was
made for request #47, for two HR partners preparing the talent review, and is for them only.

Run the pipeline first, then from the repository root:

```sh
uv run python data-pulls/hr/promotion_wait/promotion_wait_pull.py
```

The CSV goes to `data/pulls/`, which git ignores. It identifies people, so send it only to the
people the request names.

- The wait starts on the latest promotion, or on the hire date for someone never promoted, as
  `fct_promotion_wait` defines it. A change of manager or a reorganization is not a promotion.
- Three years or more means the wait started on or before the same day three years before the
  last day of the data. For 29 February, 28 February three years before is used.
- Someone is employed on the last day of the data if they were hired on or before it and had not
  left before it, as in the [headcount pull](../headcount/README.md). People on leave count as
  employed: the requester said so on #49, and the HR system records no leave anyway.
- Department, job title and manager are each person's latest.
- `last_promotion_date` is empty for someone never promoted.
- Someone who returned has a new employee ID, and their wait starts from that hire.
