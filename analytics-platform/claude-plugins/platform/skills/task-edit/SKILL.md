---
name: task-edit
description: Update what this analytics monorepo records about a task folder, including what belongs there, its track, its tools, workflow, source documents and where its domain folders go. Use when someone reports a change to a task, and also when requested work contradicts a task's documentation.
---

# Edit a task

Work from the repository root. If `analytics-platform/scripts/manage.py` is not there, say
that this skill only works in the analytics monorepo, and stop.

## Contradicted documentation

If you noticed yourself that a request disagrees with the documentation, state what the
document says and what the request assumes, and ask which is right. Edit nothing until the
requester answers.

## 1. Find where the fact lives

| Fact | Home |
|---|---|
| What belongs in the task, its layout and commands | `<slug>/README.md` |
| Tools, workflow | `tasks/<slug>/README.md` |
| Standards the task depends on | `source_documents` in `tasks/registry.yml` |
| Where domain and source folders go | `tasks/registry.yml` |
| Track: whether the work keeps running after it is delivered | `track` in `tasks/registry.yml` |

A file marked "Generated" must not be edited by hand. Change the source that its comment names,
then run the command it gives. Renaming a task's identifier is not supported; say so.

## 2. Edit

If you are on `main`, create a branch: `git switch -c task-<slug>-update`.

Make the change and keep the rest of the document as it was.

`.` (the top level) cannot be combined with other locations, and no location may be inside
another. Changing a task from `.` to sub-types therefore means moving its existing work; ask
before you do.

A task's `track` is `persistent` if its work keeps running after it is delivered, or `ad_hoc`
if it is delivered once. To change it, confirm with the requester that the new value describes
all the task's work, not one piece of it, then edit `track` in `tasks/registry.yml`.

When you add a location to `domain_folders`, create the domain folders in it:

```sh
uv run python analytics-platform/scripts/manage.py sync
```

Removing or moving a location leaves its folders behind, and validation will report them. List
what they contain and ask before moving or deleting any of it.

## 3. Verify

```sh
uv run python analytics-platform/scripts/manage.py validate
uv run python analytics-platform/scripts/check.py
```

Report what changed and the result of both. If either fails, the edit is not complete. Leave
the changes on the branch for the requester to review; commit only if asked.
