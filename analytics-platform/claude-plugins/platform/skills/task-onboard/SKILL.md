---
name: task-onboard
description: Add a new task folder, meaning a new kind of deliverable, to this analytics monorepo. Use when someone wants to onboard, add or create a task type such as a new category of work. Interviews them, runs the management script and writes the task's documentation.
---

# Onboard a task

Work from the repository root. If `analytics-platform/scripts/manage.py` is not there, say
that this skill only works in the analytics monorepo, and stop.

## 1. Interview

Read `tasks/registry.yml` and the root `README.md` layout first. If the work fits an existing
task, say so before adding another. Then ask for:

| Needed | Notes |
|---|---|
| Identifier | Lowercase words joined by hyphens; it becomes the folder name |
| What belongs there | The deliverables, and what goes elsewhere instead |
| Does the work keep running after it is delivered? | Yes, like a pipeline or a dashboard: track `persistent`. No, delivered once like an analysis or a pull: track `ad_hoc` |
| Organized by domain? | If so, where the domain folders go: the task's top level, or sub-types such as one folder per kind of deliverable |
| Tools and architecture | What the work is built with and how it runs |
| Development and approval | Only what differs from the repository-wide workflow |
| Source documents | Links to engineering standards and other references |

Never invent an answer. A task organized by source system, not by domain, is onboarded with no
domain folders; its `source_folders` entry is then added to `tasks/registry.yml` by hand.

## 2. Onboard

If you are on `main`, create a branch: `git switch -c task-<slug>`.

```sh
uv run python analytics-platform/scripts/manage.py task onboard "<slug>" \
  --description "<what belongs there>" \
  --track persistent \
  --domain-folders "<folder>"
```

Give `--track ad_hoc` instead for work delivered once. Never guess the track; ask.
`--domain-folders` takes one or more paths inside the task. Use `.` for the top level. Give the
option with no value for a task without domain folders.
`.` cannot be combined with other paths, and no path may be inside another. If the script refuses, report every
reason it gives. Do not create the folders by hand.

## 3. Document

- `<slug>/README.md`: what belongs there and its layout.
- `tasks/<slug>/README.md`: tools, workflow and source documents. Link to the other README and
  to the root workflow rather than repeating them. Leave "Nothing recorded yet." wherever you
  were told nothing.
- The layout table in the root `README.md`: add a row for the task.

If the task has Python code of its own, add a `pyproject.toml` like those of the other tasks,
add it to the workspace in the root `pyproject.toml` and run `uv lock`.

<!-- tasks:begin -->
If its tests need a pipeline build, add their folder to `CHECK_FOLDERS` in
`analytics-platform/scripts/verify.py`.

<!-- tasks:end -->

## 4. Verify

```sh
uv run python analytics-platform/scripts/manage.py validate
uv run python analytics-platform/scripts/check.py
```

Report what was created and the result of both. If either fails, the onboarding is not
complete. Leave the changes on the branch for the requester to review; commit only if asked.
