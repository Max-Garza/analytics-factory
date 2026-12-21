# Analytics platform

Items that cross teams and domains: shared libraries (`libs/`), repository scripts (`scripts/`),
standards (`docs/`) and Claude plugins (`claude-plugins/`).

`scripts/manage.py` adds, deletes and validates domains and tasks, checks that every folder
organized by source declares an owner, and clears the demo content;
the root [README](../README.md#commands) lists its commands. `scripts/check.py` runs every
quality gate. `scripts/source_documents.py` reports, shows and records changes to
[source documents](../README.md#source-documents). `scripts/briefs.py` checks
[request briefs](#requests) and turns them into issues.

<!-- tasks:begin -->
`scripts/pipeline.py` runs, serves and verifies the pipeline, which spans several tasks.

Parts of shared files between `tasks:begin` and `tasks:end` comments only serve the demo's tasks.
[Clearing the tasks](../README.md#clearing-the-tasks-too) removes them, so mark anything you add
that depends on one.

<!-- tasks:end -->
## Claude skills

The `platform` plugin guides [Claude Code](https://code.claude.com/docs) through managing
domains and tasks: it asks what it needs, runs `scripts/manage.py`, writes the documentation and
checks the result. It also interviews people about [requests](#requests). It is optional;
everything it does can be done by hand.

Install it once from the repository root, for this checkout only:

```sh
claude plugin marketplace add ./analytics-platform/claude-plugins --scope local
claude plugin install platform@analytics-monorepo --scope local
```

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

Claude may use the two edit skills on its own, for example when a request contradicts the
documentation, and asks before changing it. Only you can start a delete or sync skill.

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

### Using the interview in Claude.ai

The skill needs nothing from the repository to hold the interview. Package the committed version and
upload the file as a skill in Claude.ai:

```sh
git archive --format=zip --output=request-interview.zip HEAD:analytics-platform/claude-plugins/platform/skills request-interview
```

There it ends by giving the requester a file to send you; continue with the commands above. An
uploaded copy does not update itself: upload it again after a domain, the brief format or the skill
changes.
