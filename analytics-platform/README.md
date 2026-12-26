# Analytics platform

Items that cross teams and domains: shared libraries (`libs/`), repository scripts (`scripts/`),
standards (`docs/`) and Claude plugins (`claude-plugins/`).

`scripts/manage.py` adds, deletes and validates domains and tasks, checks that every folder
organized by source declares an owner, and clears the demo content;
the root [README](../README.md#commands) lists its commands. `scripts/check.py` runs every
quality gate. `scripts/source_documents.py` reports, shows and records changes to
[source documents](../README.md#source-documents). `scripts/briefs.py` checks
[request briefs](#requests) and turns them into issues. `scripts/plans.py` lists what exists and
checks and posts [plans](#plans). `scripts/work.py` checks and carries out the [work](#work) on a
sub-issue.

The last three, with the Claude skills and the workflows in `.github/workflows/`, make up the
analytics factory. [Its overview](docs/analytics-factory.md) follows a request through every step and
says who acts at each; the sections below give the commands and rules of each step. `docs/` also
holds the [engineering standards](docs/engineering-standards.md) and the
[limitations](docs/limitations.md).

<!-- tasks:begin -->
`scripts/pipeline.py` runs, serves and verifies the pipeline, which spans several tasks.

Parts of shared files between `tasks:begin` and `tasks:end` comments only serve the demo's tasks.
[Clearing the tasks](../README.md#clearing-the-tasks-too) removes them, so mark anything you add
that depends on one.

<!-- tasks:end -->
## Claude skills

The `platform` plugin guides [Claude Code](https://code.claude.com/docs) through managing
domains and tasks: it asks what it needs, runs `scripts/manage.py`, writes the documentation and
checks the result. It also interviews people about [requests](#requests) and [plans](#plans) the
work they need. It is optional; everything it does can be done by hand.

Install it once from the repository root, for this checkout only:

```sh
claude plugin marketplace add ./analytics-platform/claude-plugins --scope local
claude plugin install platform@analytics-monorepo --scope local
```

Where the `claude` command is not on the path, as with an IDE extension, run the same two steps in a
Claude Code session: `/plugin marketplace add ./analytics-platform/claude-plugins`, then
`/plugin install platform@analytics-monorepo`.

| Skill | What it does |
|---|---|
| `/platform:domain-onboard` | Interviews you, adds a domain and documents it |
| `/platform:domain-edit` | Updates a domain's owners, process or decision logs |
| `/platform:domain-delete` | Previews, clears blocking references and deletes a domain |
| `/platform:domain-sync` | Updates a domain's documentation for changed source documents |
| `/platform:task-onboard` | Interviews you, adds a task folder and documents it |
| `/platform:task-edit` | Updates a task's documentation and layout |
| `/platform:task-delete` | Previews, clears blocking references and deletes a task |
| `/platform:task-sync` | Finds where a task breaks its changed source documents and fixes it |
| `/platform:request-interview` | Interviews a business user and writes a request brief |
| `/platform:request-plan` | Plans the work a request needs and posts the plan |
| `/platform:work-build` | Builds one sub-issue into a pull request ready for review |

Claude may use the two edit skills on its own, for example when a request contradicts the
documentation, and asks before changing it. Only you can start a delete, sync, planning or build skill.

A sync skill ends in a pull request, which it opens only after you approve its text. That needs
the [`gh`](https://cli.github.com) CLI, signed in; without it, the skill gives the steps to do
it by hand.

The plugin loads from your working copy; run `/reload-plugins` after editing a skill.

## Requests

A request starts as a brief: a Markdown file saying what a business user wants, in their words,
and what they do not know yet. The
[brief format](claude-plugins/platform/skills/request-interview/references/brief-format.md) lists
its sections and the request types. `scripts/brief_format.py` defines both; after changing it, run
`manage.py sync`.

`/platform:request-interview` holds the conversation, writes the brief and, once you agree, creates
the issue. By hand:

```sh
uv run python analytics-platform/scripts/briefs.py validate data/requests/<name>.md
uv run python analytics-platform/scripts/briefs.py issue data/requests/<name>.md
uv run python analytics-platform/scripts/briefs.py issue data/requests/<name>.md --yes
```

The first checks a brief, or several. The second shows the issue it would become. The third creates
it, which needs the [`gh`](https://cli.github.com) CLI, signed in, and is refused if the same brief
already has an issue. **Issues are public**, so everything in a brief must be fictional: a script
can reject real-looking addresses, but not real names.

Every issue is labeled `request` and lists what is not known yet: whole sections, and points that a
section marks with `Not known:`. It is also labeled `needs-clarification`, and mentions the code
owners of its domains, when one of these is unknown:

- the request type
- the business area, in which case the platform owners are mentioned
- what is needed
- every question of one of its request types

### Clarifying a request

Such a request cannot be planned until its brief is settled. Settle the open points with the
requester, in the issue's comments or elsewhere, then, for issue 12:

```sh
uv run python analytics-platform/scripts/briefs.py fetch 12 data/requests/<name>.md
uv run python analytics-platform/scripts/briefs.py update 12 data/requests/<name>.md
uv run python analytics-platform/scripts/briefs.py update 12 data/requests/<name>.md --yes
```

`fetch` writes the brief the issue holds to a new file. Write in what is settled, and run
`validate` on it. `update` shows the issue as the new brief would make it, and changes it with
`--yes`. The issue is rebuilt as if it had been created from the new brief, so do not edit the brief
in GitHub by hand. `needs-clarification` is removed once the brief can be planned, and stays, with
the gaps left, if it cannot. Answers left only in comments change nothing: the brief is what
planning reads.

If the request already has sub-issues, `update` names the open ones and leaves them as they are.
They still describe the old brief until a new plan for it is approved.

### Using the interview in Claude.ai

The skill needs nothing from the repository to hold the interview. Package the committed version and
upload the file as a skill in Claude.ai:

```sh
git archive --format=zip --output=request-interview.zip HEAD:analytics-platform/claude-plugins/platform/skills request-interview
```

There it ends by giving the requester a file to send you; continue with the commands above. An
uploaded copy does not update itself: upload it again after a domain, the brief format or the skill
changes.

## Plans

A plan says what a request needs: what already exists and is reused, what must be built, and in which
order. It is made before any work starts, so that a missing metric, model or source is found then and
not halfway through a build. It becomes a comment on the request's issue, for a person to approve.
Once approved, each piece of work becomes a [sub-issue](#approval) of the request.

`/platform:request-plan <issue>` makes the plan: it matches the request to what exists, and scripts do
the rest. The [plan format](claude-plugins/platform/skills/request-plan/references/plan-format.md)
lists what it writes, in a file under `data/plans/`, which git ignores. By hand, for issue 12:

```sh
uv run python analytics-platform/scripts/plans.py show 12
uv run python analytics-platform/scripts/plans.py catalog
uv run python analytics-platform/scripts/plans.py check data/plans/<name>.yml
uv run python analytics-platform/scripts/plans.py publish 12 data/plans/<name>.yml
uv run python analytics-platform/scripts/plans.py publish 12 data/plans/<name>.yml --yes
```

1. `show` prints the brief, its current plan and what other open requests plan to add. It refuses a
   request labeled `needs-clarification` until its brief is [clarified](#clarifying-a-request).
2. `catalog` lists the loaded tables, models, metrics and finished work in the task folders, with known
   data problems from the domains' documents. It reads the files as they are now, so nothing has to
   be kept up to date. `scripts/catalog.py` recognizes files by their form; add a reader there for
   another tool.
3. `check` rejects names that do not exist and works out the rest.
4. `publish` shows the comment, and posts it with `--yes`. Posting needs a clean checkout of the
   latest default branch. **The comment is public.**

What `check` works out, so that nobody has to remember it:

- **Order:** work waits for whatever adds, changes or fills something it reads. Work that waits for
  itself in a circle is rejected.
- **Flags:** `pay` and `personal` come from `sensitivity` marks beside models, columns and metrics, and
  pass on to everything built on them. No mark means that nobody marked it, not that it is safe.
- **Blocked:** if no loaded table or domain document has the data, the plan asks a person and holds no
  work. Its comment shows no approval line, since a blocked plan cannot be approved.
- **Doubt:** when something looks wrong, the first plan only finds out why. Work that relies on it waits
  for the next version.

Each version is a new comment. A plan can be read back only if its comment is unchanged and its author
has a role on the repository. People ask for changes and answer questions in comments, but nothing
reads them: the next version takes them in, written by whoever plans the request again. Its
`changed` says what is new, and only that version can then be approved. Two open requests cannot plan the same thing: the later one names the
other under `shared`.

The [example requests](../README.md#the-analytics-factory) test how well the planner judges.

### Approval

A code owner approves one version of a plan by commenting the line its comment shows, for example:

```text
/approve-plan 0123456789ab
```

The characters are the start of that version's fingerprint, so an approval cannot apply to another
version. A [workflow](../.github/workflows/plan-approval.yml) then runs, without AI or secrets:

```sh
uv run python analytics-platform/scripts/plans.py create 12
uv run python analytics-platform/scripts/plans.py create 12 --yes --reply
```

The same command works by hand; without `--yes` it only shows what it would do. It counts an approval
only if the comment is unedited, newer than the plan, and the brief is unchanged. Every domain with
work needs one from its code owners, as `domains/registry.yml` on the default branch lists them. The
person who posted the plan may approve it. Questions in the plan do not stop it: each sub-issue lists
those its work needs, all of them unless a question's `about` names the work, to answer in its pull
request's spec section. A plan with nothing to build is approved and creates nothing;
a blocked plan cannot be approved.

With `--reply`, as the workflow runs it, it also comments on the request: which sub-issues it created,
updated, closed or left, that there is nothing to build, or why the approval was refused. A refused run
still fails. The comment mentions nobody, and no later run reads it as an approval or a plan. The
workflow also passes `--trigger` with the id of the comment that started it, so the reply opens by
saying whether that comment counted, and why not. Notes about other approvals that did not count then
stay in the run's log.

Each piece of work becomes a sub-issue labeled `request-work`, blocked by the sub-issues of the work it
waits for. Creation checks the plan against what exists first and refuses if it no longer fits. Run
again, it creates only what is missing and repairs links. For a newer approved version, it updates or
closes open sub-issues and never touches closed ones. It leaves any with an open pull request for a
person, and comments on it once for each version that changes or drops its work. Work under `shared`
waits for the other request's sub-issue, which must exist first.

When a request is closed, [another workflow](../.github/workflows/request-closed.yml) closes its open
sub-issues as not planned, each with a comment. One with an open pull request stays open and is told
so. The request gets one comment listing what was closed and left, unless nothing was open.
Reopening the request reopens none of them. By hand, for issue 12, once it is closed:

```sh
uv run python analytics-platform/scripts/plans.py close 12
uv run python analytics-platform/scripts/plans.py close 12 --yes --reply
```

Claude Code never approves: the planner skill forbids it, and `.claude/settings.json` denies commands
that contain the approval command. See
[limitations](docs/limitations.md#approvals-prove-an-account-not-a-person).

`scripts/tests/test_request_journeys.py` follows requests from issue to sub-issues, through
clarification, changes, answers and closing, against a simulated GitHub. The
[example requests](../README.md#the-analytics-factory) say how to walk the same paths on GitHub.

## Work

Each sub-issue moves through the stages its task's `track` sets in `tasks/registry.yml`:

| Track | Stages |
|---|---|
| `persistent` | spec, build, check, review, publish, verify, monitor |
| `ad_hoc` | spec, build, check, review, verify |

A script without AI works out every stage from evidence: the pull request that serves the sub-issue,
its checks and merge, and the run after the merge. No label, field or comment decides a stage, and
closing a sub-issue by hand does not make it done. The rules, and the evidence each stage needs, are
in [`scripts/lifecycle.py`](scripts/lifecycle.py). To see where sub-issue 14 stands, without
changing anything:

```sh
uv run python analytics-platform/scripts/work.py status 14
```

A pull request serves one sub-issue, with one line in its body, as the sub-issue and the
[template](../.github/pull_request_template.md) show:

```text
Work for #14
```

It uses no closing keyword such as `Closes #14`, so that merging does not close the sub-issue before
its work is verified. Its `Spec` section repeats each question the sub-issue lists, word for word, with the answer; who
the question is for, such as `For the requester:`, may be left out. A placeholder such as
`Not answered yet` is no answer.
A sub-issue has one open pull request at a time; a fix after a failure is a new one.

The [work check](../.github/workflows/work-check.yml), a required check, runs the default branch's
script, never the pull request's. It fails while an open question is missing or unanswered, while
another open pull request serves the sub-issue, and while a sub-issue it is blocked by is not done.
Done means its after-merge run passed every stage, not merely that it was merged. Editing the body
runs the check again, so answering a question needs no push. A pull request without a `Work for` line
is not request work, and passes. `scripts/protect_main.py` makes both `check` and `work` required.

The work check runs on `pull_request_target`, which GitHub blocks on public repositories by default:
until it is allowed, the check never starts, and no pull request can merge. A repository
administrator allows it once, under **Settings**, **Actions**, **Policies**, with an active policy
whose event rule lists `pull_request_target`. If that policy covers every workflow, its rule must
also list every event the other workflows use, such as `pull_request`, `push`, `issue_comment`,
`issues`, `schedule` and `workflow_dispatch`, or they stop running. A policy that covers only
`.github/workflows/work-check.yml` needs only `pull_request_target`. Allowing it is safe here
because the check never checks out or runs the pull request's code. See
[limitations](docs/limitations.md#approvals-prove-an-account-not-a-person).

After each merge, [another workflow](../.github/workflows/work-merged.yml) runs the remaining stages
of the sub-issue the merge serves, one step each: publish, verify and monitor for persistent work,
verify alone for ad hoc work. It stops at the first failure. Its last step comments the result of
each stage on the sub-issue. When every stage passed, it closes the sub-issue as completed, and when
that was the request's last open sub-issue, it lists on the request what was delivered, with the
answers each pull request's spec gave to the open questions, and asks for the request to be closed
once the requester agrees. It never closes the request. Run again, it posts nothing new. A failure
leaves the sub-issue open, blocked at that stage, and the work waiting for it stays blocked until a
fix passes.

Each open sub-issue also has one status comment: its track, each stage as passed, current, waiting
or blocked, and what the current stage needs. The work check rewrites it each time it runs,
including when its pull request is closed without a merge, and the after-merge run when it reports.
When a sub-issue becomes done, the after-merge run also rewrites the status of each open sub-issue
it blocks, saying whether anything else still blocks it, and whether an open pull request's work
check must be run again with a push or an edit. A run edits the comment only when the evidence
changed, and removes any copy that a cancelled or concurrent run left. Only a copy written by GitHub
Actions or by someone with a role on the repository counts. The comment is display only: no stage is
read from it, editing it changes nothing, and the next run puts it back. It is not rewritten when
other checks or reviews finish, so `work.py status` gives the latest. For a sub-issue made before
status comments, preview the comment with `status 14` and write it with:

```sh
uv run python analytics-platform/scripts/work.py status 14 --yes
```

### Building a sub-issue

[`/platform:work-build 14`](claude-plugins/platform/skills/work-build/SKILL.md) takes sub-issue 14 to
a pull request ready for review. It reads the stage from `work.py status` and refuses while a blocker
is not done. It opens a draft pull request with the `Work for` line, or continues the open one, and
answers each open question in the `Spec` section. Answers come from the plan, the catalog, you, or a
reply by the request's author or someone with a role on the repository. When nothing settles a
definition, a business rule or access to data, it asks on the sub-issue once you agree, and stops. An
answer that changes what the item adds, changes or reads needs a new version of the plan. It builds
following the task folder's `README.md`, runs `scripts/check.py` and marks the pull request ready.

It never approves or merges a pull request or closes an issue: people review and merge.
[`.claude/settings.json`](../.claude/settings.json) also denies the `gh pr`, `gh issue` and `gh api`
commands that merge, approve or close, as a guard. A request body read from a file, or another
client, is not covered: branch protection is the real gate.

The demo has no production environment, so publish builds and publishes on the runner with generated
data, and no task defines a verify or monitor check yet: those stages pass and say so, in the result
and on the request. See [limitations](docs/limitations.md#publishing-and-monitoring-are-simulated).
