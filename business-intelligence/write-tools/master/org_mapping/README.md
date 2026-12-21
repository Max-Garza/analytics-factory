# Org unit successors

Records which active team replaced each retired one. Master data stewards use it; HR figures by
org unit depend on it.

## Run it

The tool lists teams from the published data, so run the pipeline first. From the repository
root:

```sh
uv run python analytics-platform/scripts/pipeline.py run
uv run python -m streamlit run business-intelligence/write-tools/master/org_mapping/app.py
```

Choose a successor for each team, then press Save once. To remove a mapping, select its cell
and press Delete. The tool never guesses a successor.

## Apply and share a change

The tool writes `data-modeling/seeds/master/org_unit_successor.csv`, which is tracked in git.

1. Run the pipeline again. It refuses to publish if a row is invalid.
2. Commit the file on a branch and open a pull request. The change alters headcount and hiring
   figures by org unit for everyone, so that is where it is reviewed.

A record is moved to the successor only if it is dated on or after the team's retirement.
Earlier history keeps the old code.
