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

**In a real build:** agents use their own accounts or tokens, which cannot approve, and approvals come
from people signed in with the company's sign-in, ideally with a second factor for this step.

## Teams cannot approve plans

**Here:** the approval workflow uses its own token, which cannot read who is in a GitHub team. A code
owner written as `@org/team` is never confirmed, so a domain owned only by teams cannot approve.

**Why it matters:** companies usually assign ownership to teams, so that ownership survives people
moving on.

**In a real build:** a GitHub App or token with permission to read organization membership checks the
team. It is a secret, so it lives in the repository's settings and is limited to that one job.
