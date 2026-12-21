# Attrition analysis

Which circumstances go with voluntary exits. Read the [findings](findings.md), which include the
command that reproduces them.

`attrition_factors.py` holds the bands and rates; `attrition_analysis.py` reads the published
marts and writes the tables and chart. `exit_reasons.csv` and `tenure_at_exit.csv` describe all
exits; every other table stops at the end of 2024, so that later months can test a rule built on
these results.
