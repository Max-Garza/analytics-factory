# Analytics platform

Items that cross teams and domains: shared libraries (`libs/`), repository scripts (`scripts/`),
standards (`docs/`) and Claude plugins (`claude-plugins/`).

`scripts/manage.py` adds, deletes and validates domains and tasks, checks that every folder
organized by source declares an owner, and clears the demo content;
the root [README](../README.md#commands) lists its commands. `scripts/check.py` runs every
quality gate. `scripts/source_documents.py` reports, shows and records changes to
[source documents](../README.md#source-documents).

<!-- tasks:begin -->
`scripts/pipeline.py` runs, serves and verifies the pipeline, which spans several tasks.

Parts of shared files between `tasks:begin` and `tasks:end` comments only serve the demo's tasks.
[Clearing the tasks](../README.md#clearing-the-tasks-too) removes them, so mark anything you add
that depends on one.

<!-- tasks:end -->
## Claude skills

The `platform` plugin guides [Claude Code](https://code.claude.com/docs) through managing
domains and tasks: it asks what it needs, runs `scripts/manage.py`, writes the documentation and
checks the result. It is optional; everything it does can be done by hand.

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

Claude may use the two edit skills on its own, for example when a request contradicts the
documentation, and asks before changing it. Only you can start a delete or sync skill.

A sync skill ends in a pull request, which it opens only after you approve its text. That needs
the [`gh`](https://cli.github.com) CLI, signed in; without it, the skill gives the steps to do
it by hand.

The plugin loads from your working copy; run `/reload-plugins` after editing a skill.
