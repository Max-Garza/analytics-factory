# Limitations

Where this repository falls short of a real analytics factory, and what a company would need to
solve. It is a running list: add a limitation when a change introduces or reveals one, and remove it
when it is solved.

| Limitation | Affects | Status |
|---|---|---|
| [Requests start in a local skill](#requests-start-in-a-local-skill) | Business users | Open |
| [Planning does not start by itself](#planning-does-not-start-by-itself) | Analytics team | Open |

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
