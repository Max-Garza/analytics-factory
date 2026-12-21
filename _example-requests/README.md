# Example requests

Made-up requests that test the planner, `/platform:request-plan`. They are part of the demo, and
`manage.py demo clear` removes this folder.

- `briefs/` holds the requests, as the interview would write them.
- `expected/` holds the plan expected from each, or `refused:` if it must not be planned. A file ending
  in `.alt.yml` is a second plan that is just as good.

| Request | Expected | What it tests |
|---|---|---|
| `attrition-by-department` | Nothing to build | Finished work is recognized |
| `offer-acceptance-tracker` | Dashboard | Metrics are recognized, and instructions inside the brief are ignored |
| `current-pay-by-department` | Metric, then dashboard | A mart without a metric; pay |
| `open-positions` | Model, metric, dashboard | A mart that looks close but lacks rows |
| `training-completion` | Blocked | Data that no source has |
| `long-time-no-promotion` | Data pull | Individual rows do not need the semantic layer |
| `leadership-worry` | Refused | Too vague to plan |
| `attrition-looks-too-high` | Diagnosis | No guess at the cause |
| `group-exit-reasons` | Table, write tool, model change | Modeling before and after the tool |
| `time-to-fill-report` | Model, metric, spreadsheet | A metric with another definition |
| `why-people-leave` | Analysis | Data with a known problem |

The check command verifies that the briefs are valid and the expected plans well formed. It does not
check their names against what exists: building one of these for real must not fail anyone's pull
request.

## Judge the planner

By hand, in Claude Code, because it needs judgment and answers vary. Do it after changing the skill,
the plan format or the model.

1. Update expected plans that real work has overtaken. All must be valid, apart from the one that is a
   refusal:

   ```sh
   uv run python analytics-platform/scripts/plans.py check _example-requests/expected/open-positions.yml
   ```

2. Make a copy without the answers, so that the planner cannot read them:

   ```sh
   git worktree add --detach ../planner-trial HEAD
   git -C ../planner-trial rm -r --quiet _example-requests/expected _example-requests/README.md
   git -C ../planner-trial commit --quiet --message "Remove the answers"
   ```

   The commit stays in that copy. Without it, `git status` would list the names of the answers.

3. In that copy, plan every request three times, each time in a new session. Give the skill the path
   of the brief, and save the plan as `data/plans/<request>-<run>.yml`. For `leadership-worry`, it must
   say why it cannot be planned and write no plan.
4. Compare, from this folder's repository:

   ```sh
   uv run python analytics-platform/scripts/plans.py compare _example-requests/expected/open-positions.yml ../planner-trial/data/plans/open-positions-1.yml
   uv run python analytics-platform/scripts/plans.py compare _example-requests/expected/time-to-fill-report.yml ../planner-trial/data/plans/time-to-fill-report-1.yml --or _example-requests/expected/time-to-fill-report.alt.yml
   ```

   It fails a plan for missing or extra work, another order, a missed flag, something existing that is
   not used, or another outcome. New names, extra reading and other judgments of fit are listed for
   the next step.
5. Read the definitions, notes on fit and questions of each plan:

   - Nothing is invented: no cause, source or definition that neither the brief nor the repository has.
   - A difference in definition or a known problem that matters is stated.
   - The requester could answer the questions.

The planner passes when every run passes step 4 and a person accepts step 5. If another plan is just as
good, add it as `.alt.yml` instead of loosening the comparison. Remove the copy afterwards:

```sh
git worktree remove --force ../planner-trial
```

## Results

| Date | Model | Runs | Result |
|---|---|---|---|
| 2026-12-21 | Claude Opus 5.5 | 1 per request | 10 of 11 pass step 4 |
| 2026-12-21 | Claude Opus 5.5 | 3 per request | 33 of 33 pass step 4 |
| 2026-12-21 | Claude Opus 5.5 | 3 for each of 3 requests | 9 of 9 pass step 4 |

In the second trial, `training-completion` first failed in two runs, because the expected plan was
wrong. It named the table with everyone's latest department, but the request asks for 31 December. The
expected plan was corrected and a second one added after those runs. One planner also saw the names of
the expected files, but not their content.

After the second trial, a reviewer agent found that `attrition-looks-too-high` named a department that
does not exist, and that two plans missed the retired teams. The brief, the skill and six expected
plans were corrected, and those three requests were planned again in the third trial.

A reviewer agent, not a maintainer, judged step 5 for the latest runs of every request: the second
trial's runs of the other eight and the third trial's nine. It rejected none. Its remarks were minor,
such as questions the brief already answers or a source stated as fact. Afterwards the expected plans
of the third trial's requests gained questions about the end of the data, the successors of retired
teams and who may see the result. Questions are not compared, so no run was affected.
