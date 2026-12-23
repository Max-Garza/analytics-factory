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

## Walk the request journeys

By hand, on this repository's own issues, after a change to how requests move from issue to
sub-issues. The journey tests in `analytics-platform/scripts/tests/test_request_journeys.py` run the
same paths against a simulated GitHub; this walk confirms them once on GitHub itself, with the
[approval workflow](../.github/workflows/plan-approval.yml) taking part. It confirms that:

- (a) a vague request that is clarified reaches sub-issues
- (b) a vague request that is not clarified never does
- (c) a plan that someone asks to change reaches sub-issues that match the change
- (d) a plan whose questions are answered reaches sub-issues that reflect the answers

You need a clean checkout of the latest default branch, `gh` signed in, and Claude Code with the
platform plugin. In a fork or a template copy, follow
[trying it in your own copy](../README.md#trying-it-in-your-own-copy) first. **The issues are
public.** Post every approval yourself, in GitHub web: Claude Code is not allowed to. With one
maintainer, your account plays both the requester and the code owner.

A refused approval makes the workflow run fail. That is expected: the workflow replies on the issue,
saying why it refused. Every run replies there, so the Actions tab is needed only if no reply appears.

Copy the briefs under `data/requests/` with a `[test]` title, which also keeps them apart from the
closed issues of earlier walks:

```sh
for name in leadership-worry current-pay-by-department time-to-fill-report; do
  sed '1s/^# /# [test] /' "_example-requests/briefs/$name.md" > "data/requests/test-$name.md"
done
sed '1s/^# /# [test] /' _example-requests/clarified/leadership-worry.md > data/requests/test-leadership-worry-settled.md
```

### Issue 1: a vague request, (b) then (a)

1. Create it:

   ```sh
   uv run python analytics-platform/scripts/briefs.py issue data/requests/test-leadership-worry.md --yes
   ```

   Look for: the labels `request` and `needs-clarification`, and a note that mentions the code owners
   of `hr`. Call its number `N` below.
2. Run `/platform:request-plan N`. Look for: it refuses, lists what is not known and names
   `briefs.py fetch` and `update`. It writes no plan.
3. In GitHub web, comment `/approve-plan 000000000000`. Look for: a reply on the issue, headed
   "Plan approval: refused", saying that the request is too vague to plan. It mentions nobody. The
   workflow run fails, and no sub-issue appears.
4. Remove the `needs-clarification` label in GitHub web, and comment the same line again. Look for:
   another reply that refuses for the same reason.
5. Answer the open points in a comment, as the requester would. Then:

   ```sh
   uv run python analytics-platform/scripts/plans.py show N
   ```

   Look for: still refused. Comments are not read.
6. Fetch the brief, and settle one point only, so it stays vague:

   ```sh
   uv run python analytics-platform/scripts/briefs.py fetch N data/requests/test-leadership-worry-fetched.md
   ```

   Look for: the file holds the same brief as `data/requests/test-leadership-worry.md`, without the
   issue's note or gaps. In the file, replace the
   `Unknown:` line under `## Time period` with `2026, month by month.`. Then:

   ```sh
   uv run python analytics-platform/scripts/briefs.py update N data/requests/test-leadership-worry-fetched.md
   uv run python analytics-platform/scripts/briefs.py update N data/requests/test-leadership-worry-fetched.md --yes
   ```

   Look for: the preview adds `needs-clarification` again, as step 4 removed it, and the note no
   longer lists the time period. Note whether the `hr` code owners got a notification for the
   mention in the edited issue.
7. Put the settled brief in place:

   ```sh
   uv run python analytics-platform/scripts/briefs.py update N data/requests/test-leadership-worry-settled.md --yes
   ```

   Look for: `needs-clarification` is removed, the note is gone, and only the expected figure is
   listed as not known.
8. Run `/platform:request-plan N` and post the plan when it asks. Post the approval line the plan
   comment shows. Look for: a reply headed "Plan approval: done" that lists the sub-issues, and the
   request has one sub-issue per piece of work, each blocked by the work it waits for.

### Issue 2: a change to the plan, (c)

1. Create it from `data/requests/test-current-pay-by-department.md`, as in step 1 of issue 1. Call it
   `N`. Run `/platform:request-plan N` and post version 1. Do not approve it yet.
2. As the code owner, comment a change, such as: "Please also split the figures by job level."
   Run `/platform:request-plan N` again, tell it that comment is why a new version is needed, and post
   version 2. Look for: its comment says under what changed that the figures are also split by job
   level.
3. Post the approval line of version 1, copied from its comment. Look for: a reply on the issue
   that opens by saying the comment does not count, as it approves plan 1 and plan 2 is current. The
   run fails, and no sub-issue appears.
4. Post the approval line of version 2. Look for: the sub-issues say plan 2, carry the split by job
   level, and show the `pay` flag.

### Issue 3: answered questions, (d)

1. Create it from `data/requests/test-time-to-fill-report.md`. Call it `N`. Run
   `/platform:request-plan N` and post version 1. Look for: it asks at least one question. If it asks
   none, note that and stop here: this journey needs one.
2. Approve version 1. Look for: every sub-issue lists the questions under "Settle before the pull
   request".
3. Close the last sub-issue as completed. Answer the questions in a comment, as the requester would.
   Rerun the last workflow run from the Actions page. Look for: a reply headed "Plan approval:
   nothing changed" that says the comment counted and keeps each open sub-issue.
4. Run `/platform:request-plan N`, give it the answers, and post version 2 without those questions.
   Approve version 2. Look for: each open sub-issue has a comment "Updated for plan 2." and no longer
   lists the questions, and the closed one is unchanged.

### Clean up

Close the three requests as not planned, in GitHub web or with `gh issue close N --reason "not
planned"`. A [workflow](../.github/workflows/request-closed.yml) closes their open sub-issues.

Look for: each request gets a reply headed "Request closed" that lists the sub-issues it closed, and
says that reopening the request reopens none of them. Each of those sub-issues is closed as not
planned, with a comment naming the request. Then check that no open issue is labeled `request` or
`request-work`, unless it is a real request:

```sh
gh issue list --label request --state open
gh issue list --label request-work --state open
```

Searching titles for `[test]` is not enough: GitHub's search drops the brackets and finds other
issues. Then add a row to the results below.

### Results of the walks

| Date | Issues | Result |
|---|---|---|
| 2026-12-22 | #10 to #18 | (a), (b), (c) and (d) ended as described |
| 2026-12-23 | #21 to #29 | (a), (b), (c), (d) and the cleanup ended as described |

Found on 2026-12-22:

- A refused approval answers only in the workflow run, on the Actions tab. The issue shows nothing,
  so a code owner approving from GitHub web sees no reply. Since then, every run replies on the
  request, and closing a request closes its sub-issues, so the cleanup no longer needs a script.
- Whether code owners are notified when `update` adds a mention to an issue is still unknown. With
  one maintainer, the account that edits is the one mentioned, and GitHub does not notify anyone of
  their own changes. It needs a walk with a second account as code owner.

Found on 2026-12-23:

- A second walk in the same copy is refused at step 7 of issue 1: the settled brief is the same as
  the first walk's, and another request already holds it. Changing the title of each `test-*.md`
  brief, for example to `# [test 2026-12-23] ...`, gets past it.
- A refused approval lists every gap of the brief as its own bullet, each starting with the issue
  number, so the reasons are hard to read.
- When the comment that started a run approves no plan of the request, but an earlier approval of
  the current plan counts, the reply still says "The approval counted". It should first say that this
  comment did not count.
- A "nothing changed" reply says "keep #27, and repair its links" for each open sub-issue, then
  "Nothing to change". It describes what would be done if a link were wrong, so it reads as if
  something was repaired.
- The notification for a mention in an edited issue is still not checked, for the reason above.

Since then, a reply nests the gaps under their reason and opens by saying whether the comment that
started the run counted. It mentions repaired links only when there were some, and names them.
