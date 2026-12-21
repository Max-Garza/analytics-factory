---
name: task-delete
description: Delete a task folder from this analytics monorepo, with its documentation and all the work in it.
disable-model-invocation: true
---

# Delete a task

Work from the repository root. If `analytics-platform/scripts/manage.py` is not there, say
that this skill only works in the analytics monorepo, and stop.

## 1. Preview

If you are on `main`, create a branch: `git switch -c delete-task-<slug>`. Note any
uncommitted changes and tell the requester about them.

```sh
uv run python analytics-platform/scripts/manage.py task delete "<slug>"
```

This changes nothing.

## 2. Clear what blocks it

If the script refuses, it names each line that refers to the task and each project that depends
on its package. Show all of them, with a proposed edit for each. Edit only what the requester
approves, then preview again. A script or configuration that lists the task needs its entry
removed, not the whole file. Do not work around a refusal by deleting anything by hand.

## 3. Look for what the script cannot see

The script matches the task's paths only. Before asking for confirmation, search the repository
for relative links into the folder, and for the task's identifier in prose, configuration and
code, including its use as a bare folder name. Show what you find, with a proposed edit for
each.

If other code depends on the task, so that removing it means changing how that code works,
say so and recommend stopping: that is a code change of its own, to be made first.

## 4. Confirm

Show the whole preview, and point out every file marked "cannot be restored from git". Ask for
confirmation and wait. If the requester declines, undo the edits you made in steps 2 and 3, so that
nothing is left changed.

## 5. Delete

```sh
uv run python analytics-platform/scripts/manage.py task delete "<slug>" --yes
```

The script removes the task from the workspace in `pyproject.toml`. Bring the lock file up to
date with it:

```sh
uv lock
```

## 6. Verify

```sh
uv run python analytics-platform/scripts/manage.py validate
uv run python analytics-platform/scripts/check.py
```

Report what was removed and the result of both. If either fails, the deletion is not complete.
Leave the changes on the branch for the requester to review; commit only if asked.
