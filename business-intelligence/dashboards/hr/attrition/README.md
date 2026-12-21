# Attrition dashboard

Voluntary and involuntary attrition over the trailing 12 months, by month, department, job
level and location.

From the repository root, run the pipeline, start Cube and, in a second terminal, the app:

```sh
uv run python analytics-platform/scripts/pipeline.py run
uv run python analytics-platform/scripts/pipeline.py serve
uv run python -m streamlit run business-intelligence/dashboards/hr/attrition/app.py
```

- A rate is the exits in the 12 months ending with the chosen month, divided by average
  headcount over those months, as Cube's attrition measures define it. It starts once a full
  year of data exists.
- The page asks Cube once when opened. Reload it after a new pipeline run.
- A dash means no one matched, which differs from a rate of 0%.
- Departments follow the recorded org unit codes until successors are saved with the org
  mapping tool.
