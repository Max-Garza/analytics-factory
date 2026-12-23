# Limitations

Where this repository falls short of a real analytics factory, and what a company would need to
solve. It is a running list: add a limitation when a change introduces or reveals one, and remove it
when it is solved.

| Limitation | Affects | Status |
|---|---|---|
| [Requests start in a local skill](#requests-start-in-a-local-skill) | Business users | Open |
| [Planning does not start by itself](#planning-does-not-start-by-itself) | Analytics team | Open |
| [Approvals prove an account, not a person](#approvals-prove-an-account-not-a-person) | Code owners | Open |
| [Teams cannot approve plans](#teams-cannot-approve-plans) | Code owners | Open |
| [Anyone gets a reply from the workflow](#anyone-gets-a-reply-from-the-workflow) | Code owners | Open |
| [Shared work from a closed request cannot be found](#shared-work-from-a-closed-request-cannot-be-found) | Analytics team | Open |
| [Editing the newest plan brings back an older one](#editing-the-newest-plan-brings-back-an-older-one) | Code owners | Open |
| [Reopening a request reopens nothing](#reopening-a-request-reopens-nothing) | Analytics team | Open |
| [Lookups stop at 1,000 issues and pull requests](#lookups-stop-at-1000-issues-and-pull-requests) | Analytics team | Open |
| [Publishing and monitoring are simulated](#publishing-and-monitoring-are-simulated) | Analytics team | Open |

## Requests start in a local skill

**Here:** the [interview](../README.md#requests) creates an issue only when it runs in Claude Code, in
a checkout of this repository, with the `gh` CLI signed in. The skill can also be uploaded to
Claude.ai, but there it ends with a file that the requester sends to the analytics team, and someone
runs a script on it.

**Why it matters:** business users do not have a checkout or a GitHub account. Each request waits for
someone on the analytics team to pass it on.

**In a real build:** requesters use a shared interface they already have, such as Claude.ai or a chat
tool. When the interview ends, a service with its own GitHub access checks the brief with the same
rules and creates the issue. The requester's identity comes from their company sign-in, and requests
stay private to the company.

## Planning does not start by itself

**Here:** the [planner](../README.md#plans) is a local skill too. A maintainer runs it in Claude Code
for one request at a time, so writing a request does not lead to a plan.

**Why it matters:** requests wait until someone notices them, and missing data or metrics are found
later than they could be.

**In a real build:** creating a request that is clear enough to plan starts the planner, and the plan
appears on the issue for a person to approve. The planner then runs on text that others wrote, with
nobody watching. It should have read-only access, and a separate step without AI should check and
post its plan. It also needs its own credentials, a spending limit and an alert when a run fails.

## Approvals prove an account, not a person

**Here:** a plan is [approved](../README.md#approval) by a comment from a code owner's GitHub account.
Claude Code signs in to GitHub as the maintainer, so it could post that comment. The planner skill
forbids it and `.claude/settings.json` denies the obvious command, but a script cannot tell who typed
the comment.

**Why it matters:** an approval is the point where a person agrees to spend the team's time. If an
agent can give it, nobody has agreed.

The same holds for the [work lifecycle](../README.md#work): a run of the after-merge workflow for a
push to `main` counts as evidence, because only a merged pull request can push there. A repository
administrator can bypass the ruleset and push to `main`, and that push would produce a run that counts.
The evidence proves a merge to `main`, not who made it.

The work check itself needs an Actions policy that allows `pull_request_target`, which GitHub blocks on
public repositories by default. That policy is a repository setting, outside the files this repository
checks, so an administrator can change or delete it without review. The check then stops starting,
and every pull request waits for it.

**In a real build:** agents use their own accounts or tokens, which cannot approve, and approvals come
from people signed in with the company's sign-in, ideally with a second factor for this step. Nobody
can bypass the ruleset on `main`, administrators included, and any bypass raises an alert. Repository
settings, the Actions policy among them, are managed as code and reviewed like any other change.

## Teams cannot approve plans

**Here:** the approval workflow uses its own token, which cannot read who is in a GitHub team. A code
owner written as `@org/team` is never confirmed, so a domain owned only by teams cannot approve.

**Why it matters:** companies usually assign ownership to teams, so that ownership survives people
moving on.

**In a real build:** a GitHub App or token with permission to read organization membership checks the
team. It is a secret, so it lives in the repository's settings and is limited to that one job.

## Anyone gets a reply from the workflow

**Here:** the [approval workflow](../README.md#approval) replies on the request to every comment that
starts with `/approve-plan`, whoever wrote it. The reply mentions nobody and quotes nothing from the
comment.

**Why it matters:** on a public repository, a stranger can fill a request with replies, one for each
comment they post.

**In a real build:** requests are private to the company, and the workflow answers only people with a
role on the repository, or replies by editing one status comment.

## Shared work from a closed request cannot be found

**Here:** a plan can rely on work that another open request delivers, listed under `shared`.
[Creation](../README.md#approval) looks for that request's sub-issue only while the request is open
and approved. Once it is closed, even after its work is done, creation refuses, and says that the other
request must be approved first.

**Why it matters:** the request that waits can no longer get sub-issues, and the message points at the
wrong cause.

**In a real build:** creation finds the other request's sub-issues by their markers whether it is open
or closed, and a plan whose shared work now exists names it under `reused` instead.

## Editing the newest plan brings back an older one

**Here:** a plan comment that was edited no longer reads back, so the latest version that does becomes
current. Approvals of that older version count again, even ones posted before the newer plan. Only an
account with a role on the repository can edit a plan comment.

**Why it matters:** the next approval run can turn the sub-issues back to a version that people had
already replaced.

**In a real build:** plans are kept where they cannot be edited, such as a database or signed records,
and an approval refers to a version that can never go back to being current.

## Reopening a request reopens nothing

**Here:** closing a request [closes its open sub-issues](../README.md#approval) as not planned.
Reopening it leaves them closed, and creation treats a closed sub-issue as finished, so a new approval
does not bring the work back.

**Why it matters:** a request closed by mistake, or picked up again later, needs its sub-issues
reopened by hand, or planned again with new item identifiers.

**In a real build:** reopening a request reopens the sub-issues that closing it closed, and creation
tells a sub-issue closed as not planned apart from one that was done.

## Lookups stop at 1,000 issues and pull requests

**Here:** the scripts list request and sub-issues with `gh issue list --limit 1000`, and pull requests
with `gh pr list --limit 1000`. Past that, the duplicate check misses requests, creation misses
sub-issues and would create them again, and the [work lifecycle](../README.md#work) misses the pull
requests that serve a sub-issue, so it reads an older stage.

**Why it matters:** a busy team passes 1,000 sub-issues within a year or two, and more pull requests
than that.

**In a real build:** the scripts page through every result, or search for the one marker they need, or
keep the link between requests and their work in a database instead of in issue bodies.

## Publishing and monitoring are simulated

**Here:** after a merge, the [work lifecycle](../README.md#work) publishes on the workflow's runner:
it generates source data and runs the pipeline in a folder that is thrown away. Nothing is deployed,
nothing is scheduled, and no task defines a verify or monitor check yet, so those stages pass and say
that no check is defined.

**Why it matters:** done means only that the merged code runs on generated data. Nobody learns when
the work breaks later on real data.

**In a real build:** publish deploys to a production target, with its own credentials, limited to
that job. A scheduler runs persistent work, and each task defines the checks its verify and monitor
stages run, monitor turning on alerts that reach the work's owners.
