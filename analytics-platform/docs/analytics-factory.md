# The analytics factory

The analytics factory is the path a request takes from a business user's own words to finished,
verified work in this repository. Each step leaves a record on GitHub: an issue, a comment, a
sub-issue or a pull request. That makes the request traceable from start to end, and lets the next
step start from that record instead of from memory.

The work is split three ways:

- **Claude** does the steps that need judgment: it interviews the requester, plans the work and
  builds each piece. It runs only when someone starts a skill.
- **Scripts and workflows** do everything that can be decided without AI: checking briefs and plans,
  working out the order, creating sub-issues, deciding which stage work is at, and publishing.
- **People** make the decisions: a code owner approves the plan, a reviewer approves and merges each
  pull request, and the request is closed once the requester agrees.

This page explains the flow and how to run it. The commands for each step, and the rules the
scripts apply, are in the [platform README](../README.md#requests). What a real factory would still
have to solve is under [limitations](limitations.md).

## The flow

```mermaid
flowchart TD
    A[Business user makes a request] -->|"/platform:request-interview"| B[Brief]
    B -->|briefs.py issue| C[Request issue]
    C -->|"/platform:request-plan"| D[Plan comment]
    D -->|"code owner comments /approve-plan"| E[Plan approved]
    E -->|plan approval workflow| F[One sub-issue per piece of work]
    F -->|"/platform:work-build"| G[One pull request per sub-issue]
    G -->|"a person reviews and merges"| H[Merged]
    H -->|after-merge workflow| I[Sub-issue verified and closed]
    I -->|"requester agrees"| J[Request closed]
```

| Step | Who acts | How | What it leaves |
|---|---|---|---|
| 1. Request | The requester, with Claude | [`/platform:request-interview`](../README.md#requests) | A brief: what they want, in their words, and what is not known yet |
| 2. Issue | A script, once the requester agrees | `briefs.py issue`, run by the interview | An issue labeled `request`, and `needs-clarification` if the brief is too vague to plan |
| 3. Plan | A maintainer starts Claude | [`/platform:request-plan`](../README.md#plans) | A plan comment on the issue: what is reused, what to build, in which order, and open questions |
| 4. Approval | **A code owner** of each domain with work | Comments the [`/approve-plan` line](../README.md#approval) the plan shows | An approval of that exact version of the plan |
| 5. Sub-issues | The [plan approval workflow](../../.github/workflows/plan-approval.yml) | `plans.py create` | One sub-issue per piece of work, labeled `request-work`, blocked by the work it waits for |
| 6. Build | A maintainer starts Claude | [`/platform:work-build`](../README.md#building-a-sub-issue) | One pull request per sub-issue, with `Work for #<sub-issue>` and its questions answered |
| 7. Review | **A reviewer** | Approves and merges on GitHub | The merge to `main` |
| 8. Delivery | The [after-merge workflow](../../.github/workflows/work-merged.yml) | `work.py`, after each merge | Each [stage](../README.md#work) passed, the sub-issue closed, and a summary on the request after the last one |
| 9. Close | **A person**, once the requester agrees | Closes the request on GitHub | Any sub-issues still open are [closed as not planned](../README.md#approval) |

Steps 4, 7 and 9 are decisions, and only a person takes them. Claude never approves a plan, approves
or merges a pull request, or closes an issue: the skills forbid it and
[`.claude/settings.json`](../../.claude/settings.json) denies the commands. Branch protection on
`main` is the real gate; see
[limitations](limitations.md#approvals-prove-an-account-not-a-person).

### Where the state lives

Each step reads what the one before it left on GitHub, never a conversation:

- **The brief** is the request issue's body. Planning reads only the brief, so an answer given in a
  comment counts only once the brief is updated.
- **The plan** is a comment on the request. Each version is a new comment, with a fingerprint that
  its approval names.
- **The work** is the sub-issues. Each says what its piece adds, changes and reads, and which
  questions its pull request must answer.
- **The stage** of a sub-issue is worked out from evidence: its pull request, the checks, the merge
  and the run after it. No label or comment sets it, and closing a sub-issue by hand does not make
  it done. Each sub-issue's status comment only displays it.

### When a request changes course

The flow is not always straight. People steer a request in its comments, and a new version of the
brief or the plan takes their words in:

| Situation | What happens | What to do |
|---|---|---|
| The brief is too vague | The issue is labeled `needs-clarification`, mentions the code owners and cannot be planned | Settle the gaps with the requester, then [update the brief](../README.md#clarifying-a-request) |
| No source has the data | The plan is blocked: it asks a question and holds no work | Answer it, or raise the missing data as a request of its own |
| The plan needs a change | Someone asks for it in a comment | Plan again; the new version says under `changed` what is new, and only it can be approved |
| The plan has questions | The approval goes ahead; each sub-issue lists them | Answer them in the pull request's `Spec` section, or in a new plan version |
| Nothing needs building | Finished work already answers the request | Approve the plan, which creates nothing, and close the request |
| A check after the merge fails | The sub-issue stays open, blocked at that stage, and the work after it waits | Fix it in a new pull request for the same sub-issue |

## Running a request

### Before the first request

1. Follow the [setup](../../README.md#setup).
2. Install the [`gh`](https://cli.github.com) CLI, version 2.108.0 or later, and sign in with
   `gh auth login`.
3. Install the [Claude skills](../README.md#claude-skills), for this checkout only.
4. In a fork or a copy, follow
   [trying it in your own copy](../../README.md#trying-it-in-your-own-copy), so that the workflows can
   act and your approvals count. Apply the [ruleset that protects `main`](../../README.md#workflow).
   Then allow the work check to run, as [the platform README](../README.md#work) explains.

**Issues and comments are public** in a public repository. Everything in a request must be made up.

### Each request

1. **Interview.** Start Claude Code at the repository root and run `/platform:request-interview`, with
   the requester or on their behalf. Claude asks what they want, plays it back, writes the brief, and
   creates the issue once they agree. Note its number. A requester without a checkout can hold the
   interview [in Claude.ai](../README.md#using-the-interview-in-claudeai) and send you the brief.
2. **Clarify, if needed.** If the issue is labeled `needs-clarification`, settle the open points with
   the requester and [update the brief](../README.md#clarifying-a-request) until the label goes.
3. **Plan.** Run `/platform:request-plan <issue>`. Claude reads the brief and what the repository
   already has, writes the plan, checks it with the scripts and shows you the comment. It posts it
   once you agree.
4. **Approve.** A code owner of each domain with work reads the plan on GitHub and comments the
   approval line it shows, such as `/approve-plan 0123456789ab`. Type it yourself: Claude will not.
   The workflow replies on the request with the sub-issues it created, or why it refused.
5. **Build.** For each sub-issue that is not waiting for another, start a new session and run
   `/platform:work-build <sub-issue>`. Claude opens a draft pull request, settles the questions or
   asks them on the sub-issue, builds following the task folder's `README.md`, runs the check command
   and marks the pull request ready. Sub-issues that do not wait for each other can be built at the
   same time.
6. **Review and merge.** A reviewer reads the pull request and merges it once the `check` and `work`
   checks pass. The after-merge workflow then runs the remaining stages and closes the sub-issue.
   Repeat steps 5 and 6 until every sub-issue is done.
7. **Close.** When the last sub-issue is done, the workflow lists on the request what was delivered.
   Once the requester agrees that it is what they asked for, close the request.

To see where a sub-issue stands at any time, without changing anything:

```sh
uv run python analytics-platform/scripts/work.py status <sub-issue>
```

### Without Claude

Every step can be done by hand, with the same scripts the skills run. The
[platform README](../README.md) gives the commands: [requests](../README.md#requests),
[plans](../README.md#plans), [approval](../README.md#approval) and [work](../README.md#work). A
pull request for a sub-issue follows the
[pull request template](../../.github/pull_request_template.md).

## Testing the flow

- `analytics-platform/scripts/tests/test_request_journeys.py` follows requests from issue to
  sub-issues against a simulated GitHub, and runs with the check command.
- The [example requests](../../README.md#the-analytics-factory) test how well the planner judges, and
  say how to walk the same journeys on GitHub itself.
